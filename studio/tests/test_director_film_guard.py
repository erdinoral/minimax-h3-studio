"""Stale cinema saves must not reactivate another film."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(tempfile.mkdtemp(prefix="h3-film-guard-"))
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
from lib import cinema


class FilmGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)

    def test_stale_save_cannot_reactivate_the_previous_film(self):
        stale = self.client.get("/api/cinema").json()
        if not stale.get("film_id"):
            seeded = self.client.put("/api/cinema", json={
                "film_id": "film-empty",
                "title": "Bos",
                "shots": [],
                "chapters": [],
            })
            self.assertEqual(seeded.status_code, 200, seeded.text)
            stale = self.client.get("/api/cinema").json()
        stale_id = stale["film_id"]
        created = self.client.post("/api/cinema/films", json={"action": "new"}).json()
        saved = self.client.put("/api/cinema", json={
            "film_id": created["film_id"],
            "title": "Uretim",
            "chapters": ["Bolum 1"],
            "shots": [{"id": "shot-a", "text": "A courier waits.", "mode": "t2v", "chapter": "Bolum 1", "durationSec": 5}],
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        stale["film_id"] = stale_id
        stale["title"] = "gec kayit"
        rejected = self.client.put("/api/cinema", json=stale)
        self.assertEqual(rejected.status_code, 409, rejected.text)
        detail = rejected.json()["detail"]
        self.assertEqual(detail["code"], "film_mismatch")
        self.assertEqual(detail["film_id"], created["film_id"])
        active = self.client.get("/api/cinema").json()
        self.assertEqual(active["film_id"], created["film_id"])
        self.assertEqual(active["title"], "Uretim")
        self.assertEqual(len(active["shots"]), 1)

    def test_same_film_revision_conflict_keeps_the_newer_save(self):
        current = self.client.get("/api/cinema").json()
        newer = dict(current)
        newer["title"] = "yeni baslik"
        saved = self.client.put("/api/cinema", json=newer)
        self.assertEqual(saved.status_code, 200, saved.text)
        stale = dict(current)
        stale["title"] = "eski baslik"
        stale["base_updated_at"] = current.get("updated_at")
        rejected = self.client.put("/api/cinema", json=stale)
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(rejected.json()["detail"]["code"], "revision_mismatch")
        active = self.client.get("/api/cinema").json()
        self.assertEqual(active["title"], "yeni baslik")

    def test_intentional_switch_still_changes_the_active_film(self):
        before = self.client.get("/api/cinema").json()["film_id"]
        created = self.client.post("/api/cinema/films", json={"action": "new"}).json()
        self.assertNotEqual(created["film_id"], before)
        switched = self.client.post("/api/cinema/films", json={"action": "switch", "id": before})
        self.assertEqual(switched.status_code, 200, switched.text)
        self.assertEqual(self.client.get("/api/cinema").json()["film_id"], before)

    def test_deleted_film_save_does_not_replace_the_remaining_film(self):
        doomed = self.client.post("/api/cinema/films", json={"action": "new"}).json()
        remaining = self.client.get("/api/cinema").json()
        self.client.post("/api/cinema/films", json={"action": "delete", "id": doomed["film_id"]})
        active = self.client.get("/api/cinema").json()
        rejected = self.client.put("/api/cinema", json={
            "film_id": doomed["film_id"],
            "title": "silinmis",
            "shots": [],
        })
        self.assertEqual(rejected.status_code, 409, rejected.text)
        self.assertEqual(self.client.get("/api/cinema").json()["film_id"], active["film_id"])
        self.assertNotEqual(active["film_id"], doomed["film_id"])
        self.assertTrue(remaining["film_id"])


if __name__ == "__main__":
    unittest.main()
