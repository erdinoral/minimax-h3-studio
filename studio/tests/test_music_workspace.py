import tempfile
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from lib.music_workspace import create_router


class MusicWorkspaceProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        app = FastAPI()
        app.include_router(create_router(self.tmp.name))
        self.client = TestClient(app)

    def tearDown(self):
        self.tmp.cleanup()

    def test_running_linked_job_prevents_project_deletion(self):
        import json
        from pathlib import Path
        key = 'abc123def456'
        jid = '12345678-1234-1234-1234-123456789abc'
        self.save(key, 'Active', last_job={'id': jid})
        (Path(self.tmp.name) / 'jobs.json').write_text(json.dumps([{'id': jid, 'status': 'running'}]))
        response = self.client.delete(f'/api/music-workspace/projects/{key}')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.get(f'/api/music-workspace/projects/{key}').status_code, 200)

    def save(self, key, name, **state):
        body = {"version": 2, "project_id": key if key != "draft" else state.get("project_id", ""), "project_name": name}
        body.update(state)
        response = self.client.put(f"/api/music-workspace/projects/{key}", json={"name": name, "state": body})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_delete_removes_project_and_resets_only_the_matching_draft(self):
        project_id = "abc123def456"
        other_id = "1234567890ab"
        self.save(project_id, "Film 1", direction="stage")
        self.save("draft", "Film 1", project_id=project_id, direction="stage")
        self.save(other_id, "Film 2", direction="keep")

        deleted = self.client.delete(f"/api/music-workspace/projects/{project_id}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json()["id"], project_id)
        self.assertEqual(self.client.get(f"/api/music-workspace/projects/{project_id}").status_code, 404)
        listing = self.client.get("/api/music-workspace/projects").json()["projects"]
        self.assertEqual([row["id"] for row in listing], [other_id])
        draft = self.client.get("/api/music-workspace/projects/draft").json()
        self.assertEqual(draft["state"]["project_id"], "")
        self.assertEqual(draft["state"]["direction"], "")
        self.assertEqual(self.client.get(f"/api/music-workspace/projects/{other_id}").json()["state"]["direction"], "keep")

        self.assertEqual(self.client.delete(f"/api/music-workspace/projects/{project_id}").status_code, 404)
        self.assertEqual(self.client.delete("/api/music-workspace/projects/draft").status_code, 400)
        self.assertEqual(self.client.delete("/api/music-workspace/projects/not-valid").status_code, 400)

    def test_delete_leaves_a_draft_for_another_project(self):
        project_id = "abc123def456"
        kept_id = "1234567890ab"
        self.save(project_id, "Film 1", direction="gone")
        self.save("draft", "Film 2", project_id=kept_id, direction="stay")
        self.save(kept_id, "Film 2", direction="stay")

        self.assertEqual(self.client.delete(f"/api/music-workspace/projects/{project_id}").status_code, 200)
        draft = self.client.get("/api/music-workspace/projects/draft").json()
        self.assertEqual(draft["state"]["project_id"], kept_id)
        self.assertEqual(draft["state"]["direction"], "stay")
