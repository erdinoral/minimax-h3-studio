"""Isolated Motion Face Swap / Character Swap mapping checks."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright

STUDIO = Path(__file__).resolve().parents[1]
TOOLS = STUDIO / "tools"
LIVE_PORTS = {42000, 42003, 8188}
PIXEL = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="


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


def faces(count: int) -> list[dict]:
    labels = [
        "person on the left", "person on the right", "person in the center",
        "higher person on the left", "lower person on the left", "higher person on the right",
        "lower person on the right", "larger face in the center", "smaller face in the center",
        "higher person in the center",
    ]
    codes = [
        "left", "right", "center", "higher-left", "lower-left", "higher-right",
        "lower-right", "larger-center", "smaller-center", "higher-center",
    ]
    return [
        {"id": f"f{i+1}", "label": labels[i], "code": codes[i], "url": PIXEL, "file": f"f{i+1}.jpg"}
        for i in range(count)
    ]


class SwapBindingsUiTest(unittest.TestCase):
    comfy = None
    studio = None
    root = None
    base = ""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="h3-swap-ui-"))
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

    def open_motion(self, page, face_count: int):
        page.add_init_script("localStorage.setItem('h3-lang', 'tr');")
        page.route("**/api/face-lock/scan", lambda route: route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps({"video": "src.mp4", "faces": faces(face_count)}),
        ))
        upload_n = {"n": 0}

        def upload_image(route):
            upload_n["n"] += 1
            name = f"slot{upload_n['n']}.png"
            route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"name": name, "filename": name, "url": PIXEL}),
            )

        page.route("**/api/refs/upload", upload_image)
        page.route("**/api/loras", lambda route: route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps({"ok": True, "loras": [
                {"id": "face-swap", "file": "SS_FaceSwap_MiniMax_H3_REF2VA.safetensors", "ready": True},
                {"id": "character-swap", "file": "h3_character_swap_pro4500_1000.safetensors", "ready": True},
                {"id": "pika-flex-ref2va", "file": "pika_h3_flex_ref2va_comfy_bf16.safetensors", "ready": True, "category": "speed", "preset": True, "steps": 6},
            ]}),
        ))
        page.goto(self.base, wait_until="domcontentloaded")
        page.evaluate(
            """() => {
              const splash = document.getElementById('welcome-splash');
              if (splash) { splash.hidden = true; splash.setAttribute('aria-hidden', 'true'); }
            }"""
        )
        try:
            page.wait_for_selector("#hardware-onboarding[open]", timeout=2500)
            page.click("#hardware-later")
        except Exception:
            pass
        page.click("#ws-motion")
        page.wait_for_selector("#panel-mode-v2v:not(.hidden)", timeout=10000)
        page.evaluate(
            """() => window.h3SetMotionReference({
              name: 'src.mp4', filename: 'src.mp4', url: '#', seconds: 8
            })"""
        )

    def test_one_face_keeps_the_shared_image_box(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            self.open_motion(page, 3)
            page.check("#v2v-face-lock")
            page.wait_for_selector("#v2v-face-lock-faces .face-lock-pick", timeout=8000)
            page.click("#v2v-face-lock-faces .face-lock-pick")
            self.assertFalse(page.locator("#v2v-shared-images").evaluate("el => el.classList.contains('hidden')"))
            self.assertTrue(page.locator("#v2v-swap-slots").evaluate("el => el.classList.contains('hidden')"))
            self.assertEqual(page.locator("#v2v-face-lock-faces .face-lock-pick.on").count(), 1)
            browser.close()

    def test_two_faces_open_separate_portrait_slots(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            self.open_motion(page, 3)
            page.check("#v2v-face-lock")
            page.wait_for_selector("#v2v-face-lock-faces .face-lock-pick", timeout=8000)
            picks = page.locator("#v2v-face-lock-faces .face-lock-pick")
            picks.nth(0).click()
            picks.nth(1).click()
            page.wait_for_selector("#v2v-swap-slots .swap-slot", timeout=5000)
            self.assertTrue(page.locator("#v2v-shared-images").evaluate("el => el.classList.contains('hidden')"))
            self.assertEqual(page.locator("#v2v-swap-slots .swap-slot").count(), 2)
            self.assertIn("portre", page.locator("#v2v-swap-slots .swap-slot").first.inner_text().lower())
            browser.close()

    def test_uploaded_characters_bind_under_the_chosen_face(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            self.open_motion(page, 3)
            portrait = self.root / "map.png"
            portrait.write_bytes(b"fake-png")
            page.set_input_files("#v2v-image-files", [str(portrait), str(portrait), str(portrait)])
            page.wait_for_function(
                "() => document.querySelectorAll('#v2v-image-thumbs .ref-ord').length === 3",
                timeout=8000,
            )
            labels = page.locator("#v2v-image-thumbs .ref-ord").all_inner_texts()
            self.assertEqual(labels, ["Karakter 1", "Karakter 2", "Karakter 3"])
            page.check("#v2v-face-lock")
            page.wait_for_selector("#v2v-face-lock-faces .face-lock-assign", timeout=8000)
            self.assertFalse(page.locator("#v2v-shared-images").evaluate("el => el.classList.contains('hidden')"))
            cards = page.locator("#v2v-face-lock-faces .face-lock-card")
            self.assertEqual(cards.count(), 3)
            cards.nth(0).locator(".face-lock-assign").select_option(label="Karakter 1")
            page.wait_for_function(
                "() => document.querySelector('#v2v-face-lock-faces .face-lock-card .face-lock-bound')?.textContent === 'Karakter 1'",
                timeout=5000,
            )
            self.assertEqual(cards.nth(0).locator(".face-lock-bound").inner_text(), "Karakter 1")
            self.assertIn("Karakter 1", page.locator("#v2v-face-lock-note").inner_text())
            cards.nth(2).locator(".face-lock-assign").select_option(label="Karakter 1")
            page.wait_for_function(
                "() => document.querySelectorAll('#v2v-face-lock-faces .face-lock-bound')[2]?.textContent === 'Karakter 1'",
                timeout=5000,
            )
            self.assertEqual(cards.nth(0).locator(".face-lock-bound").inner_text(), "")
            self.assertEqual(cards.nth(2).locator(".face-lock-bound").inner_text(), "Karakter 1")
            browser.close()

    def test_character_swap_writes_the_assigned_character_under_the_face(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            self.open_motion(page, 3)
            portrait = self.root / "swap.png"
            portrait.write_bytes(b"fake-png")
            page.click("#v2v-kind [data-v2v-kind='swap']")
            page.set_input_files("#v2v-image-files", [str(portrait), str(portrait), str(portrait)])
            page.wait_for_function(
                "() => document.querySelectorAll('#v2v-image-thumbs .ref-ord').length === 3",
                timeout=8000,
            )
            page.check("#v2v-character-lock")
            page.wait_for_selector("#v2v-character-lock-faces .face-lock-assign", timeout=8000)
            card = page.locator("#v2v-character-lock-faces .face-lock-card").nth(0)
            card.locator(".face-lock-assign").select_option(label="Karakter 1")
            page.wait_for_function(
                "() => document.querySelector('#v2v-character-lock-faces .face-lock-bound')?.textContent === 'Karakter 1'",
                timeout=5000,
            )
            self.assertEqual(card.locator(".face-lock-bound").inner_text(), "Karakter 1")
            self.assertIn("Karakter 1", page.locator("#v2v-character-lock-note").inner_text())
            self.assertFalse(page.locator("#v2v-shared-images").evaluate("el => el.classList.contains('hidden')"))
            browser.close()

    def test_character_swap_uses_full_body_slots_and_nine_cap(self):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            self.open_motion(page, 10)
            page.click("#v2v-kind [data-v2v-kind='swap']")
            page.check("#v2v-character-lock")
            page.wait_for_selector("#v2v-character-lock-faces .face-lock-pick", timeout=8000)
            picks = page.locator("#v2v-character-lock-faces .face-lock-pick")
            self.assertEqual(picks.count(), 10)
            picks.nth(0).click()
            picks.nth(1).click()
            page.wait_for_selector("#v2v-swap-slots .swap-slot", timeout=5000)
            self.assertEqual(page.locator("#v2v-swap-slots .swap-slot").count(), 2)
            self.assertIn("tam boy", page.locator("#v2v-swap-slots .swap-slot").first.inner_text().lower())
            for index in range(2, 9):
                picks.nth(index).click()
            self.assertEqual(page.locator("#v2v-character-lock-faces .face-lock-pick.on").count(), 9)
            picks.nth(9).click()
            self.assertEqual(page.locator("#v2v-character-lock-faces .face-lock-pick.on").count(), 9)
            self.assertEqual(page.locator("#v2v-swap-slots .swap-slot").count(), 9)
            browser.close()

    def test_generate_payload_keeps_one_lock_and_maps_two_bindings(self):
        captured = []

        def capture_long(route):
            captured.append(json.loads(route.request.post_data or "{}"))
            route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"id": "job-test", "motion_long_id": "mlong-test", "jobs": [], "count": 1}),
            )

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            self.open_motion(page, 3)
            page.route("**/api/motion-transfer/long", capture_long)
            page.route("**/api/h3-acceleration", lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"spectrum_enabled": True, "sparse_enabled": True}),
            ))
            page.check("#v2v-face-lock")
            page.wait_for_selector("#v2v-face-lock-faces .face-lock-pick", timeout=8000)
            page.click("#v2v-face-lock-faces .face-lock-pick")
            portrait = self.root / "one.png"
            portrait.write_bytes(b"fake-png")
            page.set_input_files("#v2v-image-files", str(portrait))
            page.wait_for_selector("#v2v-image-thumbs img", timeout=8000)
            page.click("#btn-generate")
            page.wait_for_timeout(1500)
            self.assertTrue(captured, "single-lock generate did not submit")
            one = captured[-1]
            self.assertEqual(one.get("face_lock"), "person on the left")
            self.assertFalse(one.get("swap_bindings"))
            self.assertEqual(one.get("v2v_role"), "face_swap")
            self.assertEqual(len(one.get("ref_images") or []), 1)

            page.set_input_files("#v2v-image-files", [str(portrait), str(portrait)])
            page.wait_for_function(
                "() => document.querySelectorAll('#v2v-image-thumbs .ref-thumb').length >= 2",
                timeout=8000,
            )
            page.wait_for_selector("#v2v-face-lock-faces .face-lock-assign", timeout=8000)
            cards = page.locator("#v2v-face-lock-faces .face-lock-card")
            cards.nth(0).locator(".face-lock-assign").select_option(label="Karakter 2")
            cards.nth(1).locator(".face-lock-assign").select_option(label="Karakter 1")
            page.wait_for_function(
                "() => document.querySelectorAll('#v2v-face-lock-faces .face-lock-bound')[0]?.textContent === 'Karakter 2'"
                " && document.querySelectorAll('#v2v-face-lock-faces .face-lock-bound')[1]?.textContent === 'Karakter 1'",
                timeout=5000,
            )
            page.click("#btn-generate")
            page.wait_for_timeout(1500)
            two = captured[-1]
            self.assertEqual(len(two.get("swap_bindings") or []), 2)
            self.assertEqual(
                [item["target_label"] for item in two["swap_bindings"]],
                ["person on the left", "person on the right"],
            )
            self.assertEqual(
                [item["ref_name"] for item in two["swap_bindings"]],
                two.get("ref_images"),
            )
            self.assertEqual(two["swap_bindings"][0]["ref_name"], "slot2.png")
            self.assertEqual(two["swap_bindings"][1]["ref_name"], "slot1.png")
            self.assertFalse(two.get("face_lock"))
            self.assertIn("<Picture 1>", two.get("prompt", ""))
            self.assertIn("<Picture 2>", two.get("prompt", ""))
            self.assertFalse(two.get("background_image"))

            backdrop = self.root / "bg.png"
            backdrop.write_bytes(b"fake-png")
            page.set_input_files("#v2v-background-file", str(backdrop))
            page.wait_for_selector("#v2v-background-thumbs .ref-thumb", timeout=8000)
            self.assertIn("Arka plan", page.locator("#v2v-background-thumbs .ref-ord").inner_text())
            page.click("#btn-generate")
            page.wait_for_timeout(1500)
            bg = captured[-1]
            self.assertTrue(bg.get("background_image"))
            self.assertNotIn(bg.get("background_image"), bg.get("ref_images") or [])
            self.assertIn("Background lock:", bg.get("prompt", ""))
            self.assertIn(f"<Picture {len(bg.get('ref_images') or []) + 1}>", bg.get("prompt", ""))
            browser.close()


if __name__ == "__main__":
    unittest.main()

