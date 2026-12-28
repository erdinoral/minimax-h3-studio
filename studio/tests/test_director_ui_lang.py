"""Director replies must follow the Studio UI language, including English."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(tempfile.mkdtemp(prefix="h3-director-lang-"))
os.environ["H3_STUDIO_TEST"] = "1"
os.environ["H3_STUDIO_ROOT"] = str(ROOT)
os.environ["H3_STUDIO_DATA"] = str(ROOT / "data")
os.environ["H3_STUDIO_GALLERY"] = str(ROOT / "gallery")
os.environ["H3_COMFY_INPUT"] = str(ROOT / "input")
os.environ["H3_COMFY_OUTPUT"] = str(ROOT / "output")
os.environ["H3_STUDIO_TMP"] = str(ROOT / "tmp")
os.environ["H3_MODEL_ROOT"] = str(ROOT / "models")
os.environ["H3_STUDIO_LOGS"] = str(ROOT / "logs")
os.environ["COMFY_URL"] = "http://127.0.0.1:8794"

STUDIO = Path(__file__).resolve().parents[1]
if str(STUDIO) not in sys.path:
    sys.path.insert(0, str(STUDIO))

from lib.test_isolation import require_isolated_paths

require_isolated_paths()

from fastapi.testclient import TestClient

import server
from lib import cinema_planner
from lib.director import ui_lang_addendum


class DirectorUiLangTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)

    def test_english_request_overrides_a_turkish_session(self):
        created = self.client.post("/api/director/session?lang=tr").json()
        sid = created["session_id"]
        captured = {}

        async def fake_chat(model, messages, **kwargs):
            captured["system"] = messages[0]["content"]
            return '{"reply":"A rainy platform.","ready":false}'

        with patch.object(server.llm, "healthy", AsyncMock(return_value=True)), patch.object(
            server.llm, "resolve_model", AsyncMock(return_value="local-model")
        ), patch.object(server.llm, "chat", fake_chat):
            response = self.client.post(
                "/api/director/chat",
                json={
                    "session_id": sid,
                    "message": "Write a short English reply about a rainy platform.",
                    "ui_lang": "en",
                    "model": "local-model",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        system = captured["system"]
        english = ui_lang_addendum("en").strip()
        self.assertTrue(system.startswith(english))
        self.assertIn("Speak to the user in **English**", system)
        self.assertEqual(server._sessions[sid]["ui_lang"], "en")
        self.assertIn("A rainy platform.", response.json()["reply"])

    def test_missing_language_still_creates_a_turkish_session(self):
        captured = {}

        async def fake_chat(model, messages, **kwargs):
            captured["system"] = messages[0]["content"]
            return '{"reply":"Merhaba","ready":false}'

        with patch.object(server.llm, "healthy", AsyncMock(return_value=True)), patch.object(
            server.llm, "resolve_model", AsyncMock(return_value="local-model")
        ), patch.object(server.llm, "chat", fake_chat):
            response = self.client.post(
                "/api/director/chat",
                json={"message": "Kısa bir sahne yaz.", "model": "local-model"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("Türkçe", captured["system"])
        self.assertEqual(server._sessions[response.json()["session_id"]]["ui_lang"], "tr")

    def test_cinema_planner_keeps_the_requested_ui_language(self):
        messages = cinema_planner.planning_messages({}, {}, "A quiet morning.", 1, 5, "en")
        self.assertIn("Studio UI language: en", messages[0]["content"])


if __name__ == "__main__":
    unittest.main()
