"""Cầu nối ADB chỉ-đọc (Read-only) để liệt kê thiết bị và bắt luồng `TESTERCHECKTRACKING` trực tiếp."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import threading
from typing import Any, Callable


def _discover_adb_binary() -> str | None:
    """Tìm tệp thực thi `adb` trong PATH hoặc các thư mục Android SDK phổ biến trên Linux/macOS/Windows."""
    in_path = shutil.which("adb")
    if in_path:
        return in_path

    home = Path.home()
    candidates = [
        home / "Android" / "Sdk" / "platform-tools" / "adb",
        home / "Library" / "Android" / "sdk" / "platform-tools" / "adb",
    ]
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Android" / "Sdk" / "platform-tools" / "adb.exe")

    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def parse_adb_devices_output(output: str) -> list[dict[str, str]]:
    """Phân tích kết quả `adb devices -l` thành danh sách thiết bị kèm trạng thái & tên model."""
    devices: list[dict[str, str]] = []
    for raw_line in (output or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        meta: dict[str, str] = {}
        for token in parts[2:]:
            if ":" in token:
                k, v = token.split(":", 1)
                meta[k] = v
        devices.append(
            {
                "serial": serial,
                "state": state,
                "model": meta.get("model", meta.get("device", serial)),
                "product": meta.get("product", ""),
            }
        )
    return devices


class AdbLogcatBridge:
    """Quản lý kết nối đọc `adb logcat -v time -s TESTERCHECKTRACKING:D` an toàn trong luồng nền."""

    def __init__(self, adb_binary: str | None = None) -> None:
        if adb_binary is not None:
            self._adb_binary = adb_binary if Path(adb_binary).is_file() else None
        else:
            self._adb_binary = _discover_adb_binary()

        self._lock = threading.RLock()
        self._proc: subprocess.Popen[str] | None = None
        self._reader_thread: threading.Thread | None = None
        self._active_serial: str | None = None
        self._lines_received: int = 0
        self._last_error: str | None = None

    @property
    def is_available(self) -> bool:
        return self._adb_binary is not None

    def get_status(self) -> dict[str, Any]:
        """Trả trạng thái kết nối luồng ADB hiện tại."""
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            return {
                "adb_available": self.is_available,
                "adb_path": self._adb_binary,
                "streaming": running,
                "active_serial": self._active_serial if running else None,
                "lines_received": self._lines_received,
                "last_error": self._last_error,
            }

    def list_devices(self) -> dict[str, Any]:
        """Chạy `adb devices -l` để lấy danh sách điện thoại đang cắm cáp USB."""
        status = self.get_status()
        if not self.is_available or not self._adb_binary:
            return {
                **status,
                "devices": [],
                "message": "Máy chưa cài `adb` — bạn có thể dùng chế độ Dán Logcat từ Android Studio.",
            }
        try:
            completed = subprocess.run(
                [self._adb_binary, "devices", "-l"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            devices = parse_adb_devices_output(completed.stdout)
            return {
                **status,
                "devices": devices,
                "message": (
                    f"Tìm thấy {len(devices)} thiết bị."
                    if devices
                    else "Chưa phát hiện điện thoại Android nào qua USB (kiểm tra USB Debugging)."
                ),
            }
        except (OSError, subprocess.SubprocessError) as exc:
            return {
                **status,
                "devices": [],
                "message": f"Không thể gọi adb: {exc}",
            }

    def clear_device_logcat(self, serial: str | None = None) -> dict[str, Any]:
        """Xóa bộ đệm Logcat cũ trên thiết bị (`adb logcat -c`) khi Tester yêu cầu bắt đầu phiên sạch."""
        if not self.is_available or not self._adb_binary:
            return {"ok": False, "message": "Không tìm thấy công cụ adb trên máy."}

        target_serial = serial or self._active_serial
        cmd = [self._adb_binary]
        if target_serial:
            cmd.extend(["-s", target_serial])
        cmd.extend(["logcat", "-c"])

        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)
            if res.returncode != 0:
                err = (res.stderr or res.stdout or "Lỗi không xác định").strip()
                return {"ok": False, "message": f"Không xóa được bộ đệm Logcat: {err}"}
            return {"ok": True, "message": "Đã xóa bộ đệm Logcat cũ trên thiết bị."}
        except (OSError, subprocess.SubprocessError) as exc:
            return {"ok": False, "message": f"Lỗi gọi adb logcat -c: {exc}"}

    def start_stream(
        self,
        serial: str | None,
        on_line: Callable[[str], None],
        clear_before_start: bool = False,
    ) -> dict[str, Any]:
        """Bắt đầu luồng đọc trực tiếp `adb logcat -v time -s TESTERCHECKTRACKING:D`."""
        if not self.is_available or not self._adb_binary:
            return {
                "ok": False,
                "message": "Máy chưa có `adb`. Vui lòng dùng nút Dán Logcat.",
                **self.get_status(),
            }

        devices_info = self.list_devices()
        all_devices = devices_info["devices"]
        online_devices = [d for d in all_devices if d["state"] == "device"]
        chosen_serial = (serial or "").strip() or None
        if chosen_serial is not None:
            if chosen_serial.startswith("-"):
                return {
                    "ok": False,
                    "message": f"Mã serial thiết bị không hợp lệ: `{chosen_serial}`.",
                    **self.get_status(),
                }
            matched_dev = next((d for d in all_devices if d["serial"] == chosen_serial), None)
            if matched_dev is None:
                return {
                    "ok": False,
                    "message": f"Không tìm thấy thiết bị `{chosen_serial}` trong danh sách ADB.",
                    **self.get_status(),
                }
            if matched_dev["state"] != "device":
                hint = (
                    "Vui lòng mở màn hình điện thoại và bấm 'Cho phép gỡ lỗi USB' (Allow USB Debugging)."
                    if matched_dev["state"] == "unauthorized"
                    else f"Trạng thái hiện tại: `{matched_dev['state']}`."
                )
                return {
                    "ok": False,
                    "message": f"Thiết bị `{chosen_serial}` chưa sẵn sàng ({matched_dev['state']}). {hint}",
                    **self.get_status(),
                }
        else:
            if not online_devices:
                return {
                    "ok": False,
                    "message": "Không có thiết bị Android nào ở trạng thái `device` (đã cấp quyền USB Debugging).",
                    **self.get_status(),
                }
            chosen_serial = online_devices[0]["serial"]

        with self._lock:
            self.stop_stream()
            if clear_before_start:
                self.clear_device_logcat(chosen_serial)

            cmd = [
                self._adb_binary,
                "-s",
                chosen_serial,
                "logcat",
                "-v",
                "time",
                "-s",
                "TESTERCHECKTRACKING:D",
            ]
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                )
            except OSError as exc:
                self._last_error = str(exc)
                return {"ok": False, "message": f"Không mở được luồng adb: {exc}", **self.get_status()}

            self._proc = proc
            self._active_serial = chosen_serial
            self._lines_received = 0
            self._last_error = None

            def _reader() -> None:
                assert proc.stdout is not None
                try:
                    for raw_line in proc.stdout:
                        with self._lock:
                            self._lines_received += 1
                        on_line(raw_line)
                except Exception as exc:  # pragma: no cover
                    with self._lock:
                        self._last_error = str(exc)
                finally:
                    try:
                        proc.stdout.close()
                    except Exception:
                        pass

            thread = threading.Thread(target=_reader, name="adb-logcat-reader", daemon=True)
            self._reader_thread = thread
            thread.start()

            return {
                "ok": True,
                "message": f"Đang bắt trực tiếp TESTERCHECKTRACKING từ thiết bị `{chosen_serial}`.",
                **self.get_status(),
            }

    def stop_stream(self) -> dict[str, Any]:
        """Dừng tiến trình đọc `adb logcat` đang chạy."""
        with self._lock:
            proc = self._proc
            self._proc = None
            self._active_serial = None
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                except OSError:
                    pass
            return {
                "ok": True,
                "message": "Đã dừng luồng bắt ADB trực tiếp.",
                **self.get_status(),
            }
