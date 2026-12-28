"""Isolated HTTP checks for swap_bindings. Does not touch live Studio or Comfy."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

STUDIO = Path(__file__).resolve().parents[1]
TOOLS = STUDIO / "tools"
LIVE_PORTS = {42000, 42003, 8188}


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    if port in LIVE_PORTS:
        return free_port()
    return port


class FakeComfy(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A003
        return

    def do_GET(self):  # noqa: N802
        body = b'{"system":{"os":"test"},"devices":[]}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        self.do_GET()


def wait_http(url: str, timeout: float = 30) -> None:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as res:
                if res.status < 500:
                    return
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.2)
    raise RuntimeError(f"{url} did not become ready: {last}")


def post_json(url: str, payload: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return res.status, json.loads(res.read().decode())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode()
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            data = {"detail": body}
        return exc.code, data


class SwapBindingsApiTest(unittest.TestCase):
    comfy = None
    studio = None
    root = None
    base = ""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="h3-swap-bind-"))
        comfy_port = free_port()
        studio_port = free_port()
        while studio_port == comfy_port:
            studio_port = free_port()
        cls.comfy = ThreadingHTTPServer(("127.0.0.1", comfy_port), FakeComfy)
        Thread(target=cls.comfy.serve_forever, daemon=True).start()
        sys.path.insert(0, str(TOOLS))
        import isolated_studio
        isolated_studio.seed(cls.root)
        env = os.environ.copy()
        env.update({
            "H3_STUDIO_TEST": "1",
            "H3_STUDIO_ROOT": str(cls.root),
            "STUDIO_PORT": str(studio_port),
            "COMFY_URL": f"http://127.0.0.1:{comfy_port}",
            "STUDIO_HOST": "127.0.0.1",
        })
        cls.studio = subprocess.Popen(
            [sys.executable, str(TOOLS / "isolated_studio.py")],
            cwd=str(STUDIO),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        cls.base = f"http://127.0.0.1:{studio_port}"
        wait_http(cls.base + "/api/health")
        health = json.loads(urllib.request.urlopen(cls.base + "/api/health", timeout=5).read().decode())
        if health.get("comfy_url") != env["COMFY_URL"]:
            raise RuntimeError(f"isolated studio pointed at {health.get('comfy_url')}")
        if ":8188" in str(health.get("comfy_url")) or ":42003" in cls.base:
            raise RuntimeError("test refused a live Studio or Comfy URL")

    @classmethod
    def tearDownClass(cls):
        if cls.studio and cls.studio.poll() is None:
            cls.studio.terminate()
            try:
                cls.studio.wait(timeout=8)
            except subprocess.TimeoutExpired:
                cls.studio.kill()
        if cls.comfy:
            cls.comfy.shutdown()

    def test_duplicate_or_missing_bindings_are_rejected_before_comfy(self):
        status, data = post_json(self.base + "/api/generate", {
            "prompt": "Edit the source.",
            "duration": 5,
            "quality": "480",
            "mode": "v2v",
            "v2v_role": "face_swap",
            "ref_images": ["a.png", "b.png"],
            "ref_videos": ["src.mp4"],
            "swap_bindings": [
                {"target_id": "f1", "target_label": "person on the left", "ref_name": "a.png"},
                {"target_id": "f1", "target_label": "person on the right", "ref_name": "b.png"},
            ],
        })
        self.assertEqual(status, 400)
        self.assertIn("unique", str(data.get("detail", "")).lower())

    def test_valid_two_bindings_pass_validation_and_stop_at_blocked_comfy(self):
        status, data = post_json(self.base + "/api/generate", {
            "prompt": "Edit the source.",
            "duration": 5,
            "quality": "480",
            "mode": "v2v",
            "v2v_role": "swap",
            "ref_images": ["a.png", "b.png"],
            "ref_videos": ["src.mp4"],
            "swap_bindings": [
                {"target_id": "f1", "target_label": "person on the left", "ref_name": "a.png"},
                {"target_id": "f2", "target_label": "person on the right", "ref_name": "b.png"},
            ],
        })
        self.assertEqual(status, 503)
        self.assertIn("ComfyUI", str(data.get("detail", "")))

    def test_openapi_lists_swap_bindings(self):
        spec = json.loads(urllib.request.urlopen(self.base + "/openapi.json", timeout=10).read().decode())
        props = spec["components"]["schemas"]["GenerateBody"]["properties"]
        self.assertIn("swap_bindings", props)
        self.assertIn("face_lock", props)
        self.assertIn("background_image", props)

    def test_missing_background_image_is_rejected(self):
        status, data = post_json(self.base + "/api/generate", {
            "prompt": "Edit the source.",
            "duration": 5,
            "quality": "480",
            "mode": "v2v",
            "v2v_role": "face_swap",
            "ref_images": ["a.png"],
            "ref_videos": ["src.mp4"],
            "background_image": "missing-bg.png",
        })
        self.assertEqual(status, 400)
        self.assertIn("background", str(data.get("detail", "")).lower())


if __name__ == "__main__":
    unittest.main()
