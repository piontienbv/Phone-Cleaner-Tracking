import json
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from qa_tool.adb_bridge import AdbLogcatBridge, parse_adb_devices_output
from qa_tool.server import REPO_ROOT, create_qa_http_server, find_available_port


class ServerAndAdbBridgeTest(unittest.TestCase):
    """Kiểm thử cầu nối ADB chỉ-đọc, tự chọn cổng trống và toàn bộ REST API của HTTP Server."""

    def test_adb_bridge_handles_missing_binary_and_parses_device_list(self) -> None:
        bridge = AdbLogcatBridge(adb_binary="/nonexistent/adb_binary_xyz")
        info = bridge.list_devices()
        self.assertFalse(info["adb_available"])
        self.assertEqual([], info["devices"])

        sample_output = (
            "List of devices attached\n"
            "ACALJV5918H01039       device usb:1-2 product:LGN-LX2 model:LGN_LX2 device:HNLGN-M transport_id:4\n"
            "emulator-5554          unauthorized transport_id:5\n\n"
        )
        parsed = parse_adb_devices_output(sample_output)
        self.assertEqual(2, len(parsed))
        self.assertEqual("ACALJV5918H01039", parsed[0]["serial"])
        self.assertEqual("device", parsed[0]["state"])
        self.assertEqual("LGN_LX2", parsed[0]["model"])
        self.assertEqual("unauthorized", parsed[1]["state"])

    def test_find_available_port_falls_back_when_preferred_busy(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
            occupied.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            occupied.bind(("127.0.0.1", 0))
            occupied.listen(1)
            busy_port = occupied.getsockname()[1]
            chosen = find_available_port("127.0.0.1", preferred_port=busy_port)
            self.assertNotEqual(busy_port, chosen)
            self.assertGreater(chosen, 0)

    def test_http_api_end_to_end(self) -> None:
        bridge = AdbLogcatBridge(adb_binary="/nonexistent/adb_binary_xyz")
        httpd = create_qa_http_server(host="127.0.0.1", port=0, adb_bridge=bridge)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{port}"

        def api_get(path: str):
            with urlopen(f"{base_url}{path}", timeout=5) as resp:
                return resp.status, resp.headers, resp.read().decode("utf-8")

        def api_post(path: str, payload: dict):
            data = json.dumps(payload).encode("utf-8")
            req = Request(
                f"{base_url}{path}",
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))

        try:
            # 1. GET /api/meta
            status, _, body = api_get("/api/meta")
            self.assertEqual(200, status)
            meta = json.loads(body)
            self.assertEqual(7, len(meta["user_properties_spec"]))
            self.assertEqual(8, len(meta["events_spec"]))
            self.assertEqual(17, len(meta["feature_catalog"]))
            self.assertFalse(meta["adb"]["adb_available"])

            # 2. POST /api/logs/paste (use_demo=True)
            st, paste_res = api_post("/api/logs/paste", {"use_demo": True})
            self.assertEqual(200, st)
            self.assertGreater(paste_res["ingested_count"], 10)
            self.assertGreaterEqual(paste_res["snapshot"]["counts"]["PASS"], 10)
            self.assertGreaterEqual(paste_res["snapshot"]["counts"]["DUPLICATE"], 1)
            self.assertGreaterEqual(paste_res["snapshot"]["counts"]["FAIL"], 1)

            # 3. POST /api/calculator
            st, calc_del = api_post(
                "/api/calculator",
                {
                    "total_gb": 128,
                    "free_gb": 12.5,
                    "previous_cleaned_mb": 80,
                    "action_source": "delete",
                    "delta_mb": 30,
                },
            )
            self.assertEqual(200, st)
            self.assertEqual("5_15GB", calc_del["storage_free_bucket"])
            self.assertEqual("90", calc_del["storage_used_pct"])
            self.assertEqual("100_500MB", calc_del["total_cleaned_mb_bucket"])

            st, calc_trash = api_post(
                "/api/calculator",
                {
                    "total_gb": 128,
                    "free_gb": 12.5,
                    "previous_cleaned_mb": 80,
                    "action_source": "move_to_trash",
                    "delta_mb": 30,
                },
            )
            self.assertEqual(200, st)
            self.assertEqual(0.0, calc_trash["counted_delta_mb"])
            self.assertEqual("<100MB", calc_trash["total_cleaned_mb_bucket"])

            # 4. POST /api/session/checkpoint + /api/simulate
            _, cp_res = api_post("/api/session/checkpoint", {})
            self.assertGreater(cp_res["checkpoint_seq"], 1)
            _, _ = api_post(
                "/api/logs/paste",
                {
                    "text": (
                        "12:00:01.000 D TESTERCHECKTRACKING: logEvent: feature_action_complete "
                        "(feature_name : image_category) (action_type : delete) (items_processed : 1) "
                        "(space_saved_mb : 1.5) (compress_quality : none)\n"
                        "12:00:01.003 D TESTERCHECKTRACKING: logEvent: clean_success_param "
                        "(feature_name : image_category) (item_count : 1) (freed_mb : 1.5)\n"
                        "12:00:01.005 D TESTERCHECKTRACKING: logEvent: category_cleaner_action "
                        "(category_type : image_category) (step : action_success) (items_count : 1) (size_mb : 1.5)\n"
                    )
                },
            )
            _, sim_res = api_post(
                "/api/simulate",
                {
                    "feature_name": "image_category",
                    "action_mode": "delete",
                    "compress_quality": "none",
                },
            )
            self.assertEqual("PASS", sim_res["overall_status"])

            # 5. GET /api/export?format=md & csv
            st_md, _, md_text = api_get("/api/export?format=md")
            self.assertEqual(200, st_md)
            self.assertIn("Báo Cáo Kiểm Thử Tracking", md_text)

            st_csv, _, csv_text = api_get("/api/export?format=csv")
            self.assertEqual(200, st_csv)
            self.assertIn("seq_id,timestamp,record_type", csv_text)

            # 6. Phục vụ giao diện tĩnh Web QA Workbench
            st_html, _, html_text = api_get("/")
            self.assertEqual(200, st_html)
            self.assertIn("Phone Cleaner — Tracking QA Workbench", html_text)

            st_css, _, css_text = api_get("/static/styles.css")
            self.assertEqual(200, st_css)
            self.assertIn("--bg-app", css_text)

            st_js, _, js_text = api_get("/static/app.js")
            self.assertEqual(200, st_js)
            self.assertIn("loadInitialMeta", js_text)
            self.assertIn("adbStreaming", js_text)
            self.assertIn("safeAction", js_text)

            # 7. C2: Kiểm tra chống crash HTTP 400 trên JSON không phải object hoặc số NaN/chuỗi lỗi ở /api/calculator
            for bad_raw in (b"null", b"[]", b"123"):
                req_bad = Request(
                    f"{base_url}/api/logs/paste",
                    data=bad_raw,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(req_bad, timeout=5)
                self.assertEqual(400, ctx.exception.code)
                ctx.exception.close()

            for bad_calc in (
                {"total_gb": "NaN", "free_gb": 10},
                {"total_gb": "Infinity", "free_gb": 10},
                {"total_gb": "12,5", "free_gb": 10},
            ):
                req_calc = Request(
                    f"{base_url}/api/calculator",
                    data=json.dumps(bad_calc).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(HTTPError) as ctx2:
                    urlopen(req_calc, timeout=5)
                self.assertEqual(400, ctx2.exception.code)
                ctx2.exception.close()
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_i4_adb_start_stream_rejects_unauthorized_or_flag_serial(self) -> None:
        class StubBridge(AdbLogcatBridge):
            def __init__(self) -> None:
                super().__init__(adb_binary=None)
                self._adb_binary = "/bin/true"

            def list_devices(self):
                return {
                    **self.get_status(),
                    "devices": [
                        {"serial": "SER_UNAUTH", "state": "unauthorized", "model": "Pixel", "product": ""}
                    ],
                    "message": "1 device",
                }

        stub = StubBridge()
        res_flag = stub.start_stream("-malicious", on_line=lambda _: None)
        self.assertFalse(res_flag["ok"])
        res_unauth = stub.start_stream("SER_UNAUTH", on_line=lambda _: None)
        self.assertFalse(res_unauth["ok"])
        self.assertIn("USB Debugging", res_unauth["message"])

    def test_i5_run_sh_missing_port_arg_exits_cleanly_without_hanging(self) -> None:
        run_sh = REPO_ROOT / "run.sh"
        bad_port = subprocess.run(
            ["bash", str(run_sh), "--port"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        self.assertNotEqual(0, bad_port.returncode)

    def test_run_sh_auto_pulls_latest_code_and_handles_offline_or_dirty_tree(self) -> None:
        run_sh = REPO_ROOT / "run.sh"
        self.assertTrue(run_sh.is_file(), "Thiếu tệp run.sh ở thư mục gốc của repo")

        # 1. Chạy --check trực tiếp trên repo chưa cấu hình remote vẫn thoát 0 an toàn
        direct = subprocess.run(
            ["bash", str(run_sh), "--check"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(0, direct.returncode, direct.stdout + direct.stderr)

        # 2. Giả lập Tester đã clone repo từ origin, sau đó dev push commit mới lên origin ->
        #    khi Tester chạy ./run.sh, script tự động git pull cập nhật commit mới nhất!
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            origin_bare = tmp_path / "origin.git"
            dev_work = tmp_path / "dev"
            tester_clone = tmp_path / "tester"

            subprocess.run(["git", "init", "--bare", "-b", "main", str(origin_bare)], check=True, capture_output=True)
            subprocess.run(["git", "clone", str(REPO_ROOT), str(dev_work)], check=True, capture_output=True)
            # Copy cả run.sh hiện tại vào dev_work phòng khi chưa commit
            shutil.copy2(run_sh, dev_work / "run.sh")
            for sub in ("qa_tool", "tests"):
                if (dev_work / sub).exists():
                    shutil.rmtree(dev_work / sub)
                shutil.copytree(REPO_ROOT / sub, dev_work / sub)

            subprocess.run(["git", "-C", str(dev_work), "config", "user.email", "qa@test.local"], check=True)
            subprocess.run(["git", "-C", str(dev_work), "config", "user.name", "QA Bot"], check=True)
            subprocess.run(["git", "-C", str(dev_work), "add", "-A"], check=True)
            subprocess.run(
                ["git", "-C", str(dev_work), "commit", "--allow-empty", "-m", "chore: baseline for tester"],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(dev_work), "remote", "set-url", "origin", str(origin_bare)],
                check=True,
            )
            subprocess.run(["git", "-C", str(dev_work), "push", "-u", "origin", "main"], check=True, capture_output=True)

            # Tester clone bản cũ về máy
            subprocess.run(["git", "clone", str(origin_bare), str(tester_clone)], check=True, capture_output=True)
            old_sha = subprocess.check_output(
                ["git", "-C", str(tester_clone), "rev-parse", "HEAD"], text=True
            ).strip()

            # Dev đẩy bản cập nhật mới lên origin
            (dev_work / "VERSION_NOTE.txt").write_text("updated-spec-v2\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(dev_work), "add", "VERSION_NOTE.txt"], check=True)
            subprocess.run(
                ["git", "-C", str(dev_work), "commit", "-m", "feat: update tracking rules v2"],
                check=True,
                capture_output=True,
            )
            subprocess.run(["git", "-C", str(dev_work), "push", "origin", "main"], check=True, capture_output=True)
            latest_sha = subprocess.check_output(
                ["git", "-C", str(dev_work), "rev-parse", "HEAD"], text=True
            ).strip()
            self.assertNotEqual(old_sha, latest_sha)

            # Tester chạy ./run.sh --check -> phải tự kéo commit mới nhất về!
            pull_run = subprocess.run(
                ["bash", str(tester_clone / "run.sh"), "--check"],
                cwd=str(tester_clone),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(0, pull_run.returncode, pull_run.stdout + pull_run.stderr)
            tester_sha_after = subprocess.check_output(
                ["git", "-C", str(tester_clone), "rev-parse", "HEAD"], text=True
            ).strip()
            self.assertEqual(latest_sha, tester_sha_after)
            self.assertTrue((tester_clone / "VERSION_NOTE.txt").is_file())

            # 3. Nếu remote bị mất kết nối / sai URL -> vẫn cảnh báo và không crash (exit 0)
            subprocess.run(
                ["git", "-C", str(tester_clone), "remote", "set-url", "origin", "/nonexistent/offline_repo.git"],
                check=True,
            )
            offline_run = subprocess.run(
                ["bash", str(tester_clone / "run.sh"), "--check"],
                cwd=str(tester_clone),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(0, offline_run.returncode, offline_run.stdout + offline_run.stderr)


if __name__ == "__main__":
    unittest.main()
