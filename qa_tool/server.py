"""HTTP Server Local (Zero-dependency Python 3) phục vụ giao diện Web QA và REST API."""

from __future__ import annotations

import argparse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
import os
from pathlib import Path
import socket
import subprocess
from typing import Any
from urllib.parse import parse_qs, urlparse
import webbrowser

from qa_tool.adb_bridge import AdbLogcatBridge
from qa_tool.spec_v104 import (
    BYTES_PER_GB,
    BYTES_PER_MB,
    CATEGORY_CATALOG,
    DEMO_LOG_SAMPLE,
    DUAL_EMISSION_FEATURES,
    EVENTS_SPEC,
    FEATURE_CATALOG,
    NEWLY_ADDED_FUNNEL_FEATURES,
    QA_SCENARIOS,
    USER_PROPERTIES_SPEC,
    bytes_to_mb,
    resolvable_cleaned_delta_bytes,
    resolve_storage_free_bucket,
    resolve_storage_used_pct,
    resolve_total_cleaned_mb_bucket,
)
from qa_tool.validator import TrackingQaSession

PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
REPO_ROOT = PACKAGE_DIR.parent


def get_git_version_info(repo_root: Path = REPO_ROOT) -> dict[str, str]:
    """Đọc mã commit ngắn và thời điểm cập nhật gần nhất của repo để hiển thị trên thanh trạng thái QA."""
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_root), "log", "-1", "--format=%h|%ci|%s"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res.returncode == 0 and "|" in res.stdout:
            sha, date_str, subject = res.stdout.strip().split("|", 2)
            return {"sha": sha, "date": date_str, "subject": subject}
    except (OSError, subprocess.SubprocessError):
        pass
    return {"sha": "local", "date": "", "subject": "Phiên bản cục bộ"}


def find_available_port(host: str = "127.0.0.1", preferred_port: int = 8765) -> int:
    """Chọn cổng `preferred_port` nếu đang rảnh; nếu bận tự động tìm cổng trống kế tiếp."""
    for candidate in [preferred_port, *range(preferred_port + 1, preferred_port + 30), 0]:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, candidate))
                return int(sock.getsockname()[1])
            except OSError:
                continue
    return 0


class QaHttpServer(ThreadingHTTPServer):
    """ThreadingHTTPServer giữ trạng thái phiên kiểm thử và cầu nối ADB."""

    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class: type[BaseHTTPRequestHandler],
        session: TrackingQaSession,
        adb_bridge: AdbLogcatBridge,
        git_info: dict[str, str],
    ) -> None:
        super().__init__(server_address, handler_class)
        self.session = session
        self.adb_bridge = adb_bridge
        self.git_info = git_info

    def server_close(self) -> None:
        self.adb_bridge.stop_stream()
        super().server_close()


class QaRequestHandler(BaseHTTPRequestHandler):
    """Xử lý yêu cầu tĩnh (`/`, `/static/*`) và REST API (`/api/*`)."""

    server: QaHttpServer  # type: ignore[assignment]

    def log_message(self, fmt: str, *args: Any) -> None:
        if os.environ.get("QA_VERBOSE") == "1":
            super().log_message(fmt, *args)

    def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_text(
        self,
        content: str,
        content_type: str,
        filename: str | None = None,
        status: int = HTTPStatus.OK,
    ) -> None:
        raw = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        raw_len = self.headers.get("Content-Length", "0") or "0"
        try:
            length = int(raw_len)
        except ValueError as exc:
            raise ValueError(f"Content-Length không hợp lệ: {raw_len}") from exc
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        if not raw.strip():
            return {}
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Payload JSON bắt buộc phải là một object {...}.")
        return parsed

    def _serve_static(self, rel_path: str) -> None:
        safe_target = (STATIC_DIR / rel_path).resolve()
        if not str(safe_target).startswith(str(STATIC_DIR.resolve())) or not safe_target.is_file():
            self._send_json({"error": "Không tìm thấy tệp tĩnh."}, status=HTTPStatus.NOT_FOUND)
            return

        mime, _ = mimetypes.guess_type(str(safe_target))
        content_type = mime or "application/octet-stream"
        data = safe_target.read_bytes()
        self.send_response(HTTPStatus.OK)
        if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        else:
            self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path in {"/", "/index.html"}:
            self._serve_static("index.html")
            return

        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            self._serve_static(rel)
            return

        if path == "/api/meta":
            self._send_json(
                {
                    "git_version": self.server.git_info,
                    "user_properties_spec": USER_PROPERTIES_SPEC,
                    "events_spec": EVENTS_SPEC,
                    "feature_catalog": FEATURE_CATALOG,
                    "category_catalog": CATEGORY_CATALOG,
                    "dual_emission_features": list(DUAL_EMISSION_FEATURES),
                    "newly_added_funnel_features": list(NEWLY_ADDED_FUNNEL_FEATURES),
                    "scenarios": QA_SCENARIOS,
                    "adb": self.server.adb_bridge.list_devices(),
                }
            )
            return

        if path == "/api/session":
            since_raw = query.get("since", ["0"])[0]
            since_seq = int(since_raw) if since_raw.isdigit() else 0
            snap = self.server.session.get_snapshot(since_seq=since_seq)
            snap["adb"] = self.server.adb_bridge.get_status()
            self._send_json(snap)
            return

        if path == "/api/adb/devices":
            self._send_json(self.server.adb_bridge.list_devices())
            return

        if path == "/api/export":
            fmt = query.get("format", ["md"])[0].lower()
            if fmt == "csv":
                csv_text = self.server.session.export_csv_report()
                self._send_text(csv_text, "text/csv", filename="phone_cleaner_tracking_qa_report.csv")
            else:
                md_text = self.server.session.export_markdown_report()
                self._send_text(
                    md_text,
                    "text/markdown",
                    filename="phone_cleaner_tracking_qa_report.md",
                )
            return

        self._send_json({"error": f"Đường dẫn không tồn tại: {path}"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except (json.JSONDecodeError, ValueError) as exc:
            self._send_json({"error": f"Dữ liệu đầu vào không hợp lệ: {exc}"}, status=HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/logs/paste":
            text = DEMO_LOG_SAMPLE if body.get("use_demo") else str(body.get("text", ""))
            evaluated = self.server.session.ingest_text(text)
            self._send_json(
                {
                    "ok": True,
                    "ingested_count": len(evaluated),
                    "snapshot": self.server.session.get_snapshot(),
                }
            )
            return

        if path == "/api/logs/reset":
            keep_verdicts = bool(body.get("keep_verdicts", True))
            self.server.session.reset_logs(keep_verdicts=keep_verdicts)
            self._send_json({"ok": True, "snapshot": self.server.session.get_snapshot()})
            return

        if path == "/api/session/checkpoint":
            cp = self.server.session.mark_checkpoint()
            self._send_json(
                {
                    "ok": True,
                    "checkpoint_seq": cp,
                    "snapshot": self.server.session.get_snapshot(),
                }
            )
            return

        if path == "/api/session/verdict":
            item_id = str(body.get("item_id", "")).strip()
            verdict = str(body.get("verdict", "")).strip()
            note = str(body.get("note", ""))
            if not item_id or not verdict:
                self._send_json(
                    {"error": "Thiếu item_id hoặc verdict."},
                    status=HTTPStatus.BAD_REQUEST,
                )
                return
            try:
                saved = self.server.session.set_manual_verdict(item_id, verdict, note)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json({"ok": True, "saved": saved, "snapshot": self.server.session.get_snapshot()})
            return

        if path == "/api/simulate":
            if "scenario_id" in body and body["scenario_id"]:
                try:
                    res = self.server.session.evaluate_scenario(str(body["scenario_id"]))
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                    return
                self._send_json(res)
                return

            feature_name = str(body.get("feature_name", "image_category"))
            action_mode = str(body.get("action_mode", "scan_has_items"))
            compress_quality = str(body.get("compress_quality", "balanced"))
            try:
                res = self.server.session.evaluate_custom_simulation(
                    feature_name=feature_name,
                    action_mode=action_mode,
                    compress_quality=compress_quality,
                )
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            self._send_json(res)
            return

        if path == "/api/calculator":
            def _parse_num(key: str, default_val: float) -> float:
                raw_v = body.get(key, default_val)
                if raw_v is None or raw_v == "":
                    return default_val
                if isinstance(raw_v, bool) or not isinstance(raw_v, (int, float, str)):
                    raise ValueError(f"Trường `{key}` phải là số thực không âm.")
                val = float(raw_v)
                if not math.isfinite(val) or val < 0.0 or val > 1_000_000_000.0:
                    raise ValueError(f"Giá trị `{key}` ({raw_v}) phải là số hữu hạn không âm.")
                return val

            try:
                total_gb = _parse_num("total_gb", 128.0)
                free_gb = _parse_num("free_gb", 10.0)
                prev_cleaned_mb = _parse_num("previous_cleaned_mb", 0.0)
                delta_mb = _parse_num("delta_mb", 0.0)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            action_source = str(body.get("action_source", "delete"))

            total_bytes = max(0, int(round(total_gb * BYTES_PER_GB)))
            free_bytes = max(0, int(round(free_gb * BYTES_PER_GB)))
            prev_bytes = max(0, int(round(prev_cleaned_mb * BYTES_PER_MB)))
            reported_delta_bytes = max(0, int(round(delta_mb * BYTES_PER_MB)))
            counted_delta_bytes = resolvable_cleaned_delta_bytes(action_source, reported_delta_bytes)
            new_total_bytes = max(0, prev_bytes + counted_delta_bytes)

            self._send_json(
                {
                    "storage_free_bucket": resolve_storage_free_bucket(free_bytes),
                    "storage_used_pct": resolve_storage_used_pct(total_bytes, free_bytes),
                    "reported_space_saved_mb": bytes_to_mb(max(0, reported_delta_bytes)),
                    "counted_delta_mb": bytes_to_mb(counted_delta_bytes),
                    "new_total_cleaned_mb": bytes_to_mb(new_total_bytes),
                    "previous_cleaned_bucket": resolve_total_cleaned_mb_bucket(prev_bytes),
                    "total_cleaned_mb_bucket": resolve_total_cleaned_mb_bucket(new_total_bytes),
                    "bucket_changed": (
                        resolve_total_cleaned_mb_bucket(prev_bytes)
                        != resolve_total_cleaned_mb_bucket(new_total_bytes)
                    ),
                }
            )
            return

        if path == "/api/adb/start":
            serial = body.get("serial")
            clear_first = bool(body.get("clear_before_start", False))
            res = self.server.adb_bridge.start_stream(
                serial=str(serial) if serial else None,
                on_line=lambda line: self.server.session.ingest_line(line),
                clear_before_start=clear_first,
            )
            self._send_json(res)
            return

        if path == "/api/adb/stop":
            self._send_json(self.server.adb_bridge.stop_stream())
            return

        if path == "/api/adb/clear":
            serial = body.get("serial")
            res = self.server.adb_bridge.clear_device_logcat(str(serial) if serial else None)
            self._send_json(res)
            return

        self._send_json({"error": f"Endpoint không tồn tại: {path}"}, status=HTTPStatus.NOT_FOUND)


def create_qa_http_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    session: TrackingQaSession | None = None,
    adb_bridge: AdbLogcatBridge | None = None,
) -> QaHttpServer:
    """Khởi tạo thực thể `QaHttpServer` phục vụ cả chạy thật và chạy kiểm thử tự động."""
    actual_port = port if port == 0 else find_available_port(host, preferred_port=port)
    qa_session = session if session is not None else TrackingQaSession()
    bridge = adb_bridge if adb_bridge is not None else AdbLogcatBridge()
    git_info = get_git_version_info()
    return QaHttpServer((host, actual_port), QaRequestHandler, qa_session, bridge, git_info)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Khởi chạy Web Tool QA kiểm thử tracking Phone Cleaner (Ver 1.0.4)."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Địa chỉ lắng nghe (mặc định: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Cổng ưu tiên (mặc định: 8765)")
    parser.add_argument(
        "--open-browser",
        action="store_true",
        help="Tự động mở trình duyệt mặc định sau khi khởi tạo server.",
    )
    args = parser.parse_args()

    httpd = create_qa_http_server(host=args.host, port=args.port)
    actual_host, actual_port = httpd.server_address[:2]
    url = f"http://{actual_host}:{actual_port}"

    print("=" * 68)
    print("  PHONE CLEANER — TOOL QA KIỂM THỬ TRACKING (VER 1.0.4)")
    print(f"  Phiên bản Git : {httpd.git_info['sha']} ({httpd.git_info['subject']})")
    print(f"  Địa chỉ Web   : {url}")
    print(
        f"  Trạng thái ADB: {'Sẵn sàng (' + str(httpd.adb_bridge.get_status()['adb_path']) + ')' if httpd.adb_bridge.is_available else 'Chưa cài adb (Chế độ Dán Logcat & Mô phỏng)'}"
    )
    print("  Nhấn Ctrl+C để dừng công cụ.")
    print("=" * 68, flush=True)

    if args.open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nĐang đóng Tool QA...", flush=True)
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
