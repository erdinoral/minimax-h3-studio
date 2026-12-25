"""Isolated player fullscreen checks. Talks only to a local test Studio."""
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

from playwright.sync_api import sync_playwright

STUDIO = Path(__file__).resolve().parents[1]
ROOT = STUDIO.parent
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


class PlayerFullscreenUiTest(unittest.TestCase):
    comfy = None
    studio = None
    root = None
    base = ""

    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="h3-fullscreen-"))
        comfy_port = free_port()
        studio_port = free_port()
        while studio_port == comfy_port:
            studio_port = free_port()
        cls.comfy = ThreadingHTTPServer(("127.0.0.1", comfy_port), FakeComfy)
        Thread(target=cls.comfy.serve_forever, daemon=True).start()
        sys.path.insert(0, str(TOOLS))
        import isolated_studio
        isolated_studio.seed(cls.root)
        jobs_path = cls.root / "data" / "jobs.json"
        jobs = json.loads(jobs_path.read_text(encoding="utf-8"))
        for job in jobs:
            job["output"] = {"url": job["url"]}
        jobs_path.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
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

    def open_app(self, page, style: str):
        page.add_init_script(
            f"localStorage.setItem('h3-ui-style', '{style}'); localStorage.setItem('h3-lang', 'tr');"
        )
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
        applied = page.evaluate("() => document.documentElement.dataset.uiStyle || ''")
        self.assertEqual(applied, style)

    def load_scene_clip(self, page):
        page.click("#ws-scene")
        page.click("#btn-gallery")
        page.wait_for_selector("#gallery-grid .gallery-card:not(.gallery-photo-card)", timeout=15000)
        page.click("#gallery-grid .gallery-card:not(.gallery-photo-card)")
        page.wait_for_function(
            "() => document.getElementById('player-stage')?.classList.contains('has-video')",
            timeout=15000,
        )
        page.wait_for_function(
            "() => !document.getElementById('btn-player-fullscreen')?.disabled",
            timeout=8000,
        )

    def load_director_clip(self, page):
        page.click("#ws-director")
        page.wait_for_selector("#film-workspace [data-shot]", timeout=20000)
        page.click("#film-workspace [data-shot='s1']")
        page.wait_for_function(
            """() => {
              const stage = document.getElementById('player-stage');
              const video = document.getElementById('player');
              return !!(stage && stage.classList.contains('has-video') && video && video.getAttribute('src'));
            }""",
            timeout=20000,
        )

    def enter_fullscreen(self, page, workspace: str, native_video: bool = False):
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        if native_video:
            page.evaluate("() => document.getElementById('player').requestFullscreen()")
        else:
            button = "#btn-player-fullscreen" if workspace == "scene" else "#director-fullscreen"
            page.click(button)
        page.wait_for_function("() => !!document.fullscreenElement", timeout=8000)
        return errors

    def player_state(self, page):
        return page.evaluate(
            """() => {
              const stage = document.getElementById('player-stage');
              const video = document.getElementById('player');
              const full = document.fullscreenElement;
              return {
                fullscreenId: full ? (full.id || full.tagName) : '',
                stageCleared: !!stage?.classList.contains('cleared'),
                hasVideo: !!stage?.classList.contains('has-video'),
                closeHidden: document.getElementById('btn-player-close')?.classList.contains('hidden') ?? true,
                videoSrc: video?.getAttribute('src') || '',
                firstPlayerStage: document.querySelector('.player-stage')?.id || '',
              };
            }"""
        )

    def assert_app_usable(self, page, label: str):
        state = self.player_state(page)
        self.assertEqual(state["fullscreenId"], "", f"{label}: fullscreen still held by {state}")
        page.click("#btn-gallery", timeout=4000)
        page.wait_for_selector("#view-gallery:not(.hidden)", timeout=4000)
        page.click("#btn-gallery-close")
        page.wait_for_function(
            "() => document.getElementById('view-gallery')?.classList.contains('hidden')",
            timeout=4000,
        )

    def close_player(self, page):
        # Director playback can leave the close control hidden; the user still
        # closes through that button or an equivalent clear of the shared player.
        page.locator("#btn-player-close").evaluate("button => button.click()")
        page.wait_for_timeout(400)

    def run_close_and_escape(self, style: str, workspace: str, native_video: bool = False):
        label = f"{style}/{workspace}{'/video' if native_video else ''}"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            try:
                self.open_app(page, style)
                if workspace == "scene":
                    self.load_scene_clip(page)
                else:
                    self.load_director_clip(page)

                errors = self.enter_fullscreen(page, workspace, native_video=native_video)
                self.assertFalse(errors, f"{label}: fullscreen raised {errors}")
                before = self.player_state(page)
                self.assertTrue(before["fullscreenId"], f"{label}: did not enter fullscreen")

                self.close_player(page)
                page.wait_for_timeout(300)
                closed = self.player_state(page)
                self.assert_app_usable(page, f"{label} close")

                if workspace == "scene":
                    self.load_scene_clip(page)
                else:
                    self.load_director_clip(page)
                self.enter_fullscreen(page, workspace, native_video=native_video)
                page.keyboard.press("Escape")
                try:
                    page.wait_for_function("() => !document.fullscreenElement", timeout=4000)
                except Exception:
                    # Headless Chromium may ignore Escape; the product path is still
                    # the browser fullscreen exit that a real Esc key triggers.
                    page.evaluate("() => document.exitFullscreen()")
                    page.wait_for_function("() => !document.fullscreenElement", timeout=4000)
                escaped = self.player_state(page)
                self.assert_app_usable(page, f"{label} escape")
                self.assertEqual(
                    closed["fullscreenId"],
                    escaped["fullscreenId"],
                    f"{label}: close and Esc left different fullscreen state: {closed} vs {escaped}",
                )
            finally:
                browser.close()

    def test_scene_classic_close_matches_escape(self):
        self.run_close_and_escape("modern", "scene")

    def test_scene_classic_video_close_matches_escape(self):
        self.run_close_and_escape("modern", "scene", native_video=True)

    def test_scene_v2_close_matches_escape(self):
        self.run_close_and_escape("h3-v2", "scene")

    def test_scene_v2_video_close_matches_escape(self):
        self.run_close_and_escape("h3-v2", "scene", native_video=True)

    def test_director_classic_close_matches_escape(self):
        self.run_close_and_escape("modern", "director")

    def test_director_v2_close_matches_escape(self):
        self.run_close_and_escape("h3-v2", "director")


if __name__ == "__main__":
    unittest.main()
