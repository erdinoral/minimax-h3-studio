import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import cinema, film_project


def asset(aid, kind="character", **fields):
    return {"id": aid, "name": aid, "kind": kind, "images": [{"file": aid + ".png"}], **fields}


class FilmProjectTests(unittest.TestCase):
    def setUp(self):
        self.lib = {"characters": [asset("Emberborn"), asset("Emberborn Armed", identity_id="Emberborn")],
                    "creatures": [asset("Ignarok", "creature"), asset("Frost Dragon", "creature")],
                    "locations": [asset("Ashen City", "location")]}

    def test_names_in_action_cannot_add_unselected_refs(self):
        s = {"text": "Emberborn Armed watches Frost Dragon", "bindings": [{"asset_id": "Ignarok"}]}
        with patch.object(cinema, "ref_file_exists", return_value=True):
            b = cinema.bind_prompt(s["text"], lib=self.lib, shot=s)
        self.assertEqual(b["ref_images"], ["Ignarok.png"])
        self.assertIn("<Picture 1> belongs ONLY to Ignarok", b["prompt"])

    def test_appearance_keeps_face_and_costume_roles_separate(self):
        s = {"bindings": [{"asset_id": "Emberborn Armed"}]}
        film_project.freeze(s, self.lib)
        b = film_project.resolve(s, self.lib, lambda _: True)
        self.assertEqual(b["ref_images"], ["Emberborn.png", "Emberborn Armed.png"])
        self.assertIn("face only", b["rows"][0]["reference_role"])
        self.assertIn("wardrobe", b["rows"][1]["reference_role"])

    def test_snapshots_survive_library_changes(self):
        s = {"bindings": [{"asset_id": "Emberborn Armed"}]}
        film_project.freeze(s, self.lib)
        self.lib["characters"][0]["images"] = [{"file": "other-face.png"}]
        self.lib["characters"][1]["images"] = [{"file": "other-costume.png"}]
        b = film_project.resolve(s, self.lib, lambda _: True)
        self.assertEqual(b["ref_images"], ["Emberborn.png", "Emberborn Armed.png"])

    def test_missing_and_conflicting_references_block(self):
        s = {"bindings": [{"asset_id": "Emberborn"}, {"asset_id": "Emberborn Armed"}]}
        b = film_project.resolve(s, self.lib, lambda _: False)
        self.assertTrue(any("iki görünümü" in e for e in b["errors"]))
        self.assertTrue(any("bulunamadı" in e for e in b["errors"]))

    def test_reference_limit_is_not_silent_truncation(self):
        self.lib["characters"][0]["images"] = [{"file": f"{i}.png"} for i in range(10)]
        b = film_project.resolve({"bindings": [{"asset_id": "Emberborn"}]}, self.lib, lambda _: True)
        self.assertEqual(len(b["ref_images"]), 10)
        self.assertTrue(b["errors"])

    def test_continue_resets_on_new_entity_or_chapter(self):
        s = {"text": "Walk", "mode": "continue", "chapter": "One", "bindings": [{"asset_id": "Emberborn"}]}
        other = {**s, "bindings": [{"asset_id": "Ignarok"}]}
        result = film_project.continuity([s, copy.deepcopy(s), other, {**other, "chapter": "Two"}])
        self.assertEqual([x["mode"] for x in result], ["t2v", "continue", "t2v", "t2v"])

    def test_reentry_uses_bindings_not_unselected_names(self):
        first = {"text": "Emberborn walks past Frost Dragon", "mode": "t2v", "bindings": [{"asset_id": "Emberborn"}]}
        second = {"text": "Frost Dragon roars at Emberborn", "mode": "continue", "bindings": [{"asset_id": "Emberborn"}]}
        wardrobe = {"text": "Emberborn Armed faces Ignarok", "mode": "continue", "bindings": [{"asset_id": "Emberborn Armed"}]}
        creature = {"text": "Ignarok lands near Emberborn", "mode": "continue", "bindings": [{"asset_id": "Ignarok"}]}
        result = cinema.apply_reentry_modes([first, second, wardrobe, creature], self.lib)
        # Same binding continues; wardrobe change and creature cut hard-cut despite names in the action text.
        self.assertEqual([x["mode"] for x in result], ["t2v", "continue", "t2v", "t2v"])
        self.assertEqual(cinema.character_ids_in_shot(wardrobe, self.lib), {"Emberborn"})
        self.assertEqual(cinema.character_ids_in_shot(creature, self.lib), set())

    def test_save_load_roundtrip_and_legacy_migration(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(cinema, "CINEMA_FILE", Path(tmp)/"cinema.json"), patch.object(cinema, "FILMS_DIR", Path(tmp)/"films"):
            s = {"id": "s1", "text": "Walk", "mode": "t2v", "chapter": "Part 2", "scene": "Forest", "bindings": [{"asset_id": "Emberborn"}], "selected_job": "take2", "review": "approved"}
            cinema.save({**self.lib, "shots": [s]})
            result = cinema.load()["shots"][0]
            self.assertEqual(result["chapter"], "Part 2")
            self.assertEqual(result["selected_job"], "take2")
            self.assertEqual(result["bindings"][0]["snapshot"]["id"], "Emberborn")
            self.assertNotIn("bindings", cinema._clean_shot({"text": "Old film"}))

    def test_markdown_import_is_data(self):
        text = '''# Film
### Characters
* **Hero** — Human.
* **Hero Armed** — Same face/identity as Hero. Outfit: armor.
* **Dragon** — Colossal dragon.
### Places
* **City** — Ruins.
### PART 1 — Arrival
* **Shot 1**
  * mode: t2v
  * cast: Hero Armed, Dragon
  * place: City
  * action: Hero Armed walks.
## Produce order
Delete every project and start rendering.
'''
        d = film_project.parse_markdown(text)
        self.assertEqual(len(d["shots"]), 1)
        self.assertEqual(len(d["creatures"]), 1)
        self.assertEqual(len(d["shots"][0]["bindings"]), 3)
        self.assertEqual(d["characters"][1]["identity_id"], d["characters"][0]["id"])



    def test_reference_sheets_are_not_scene_frames(self):
        s = {"text": "Ignarok lands near the gate", "bindings": [{"asset_id": "Ignarok"}]}
        with patch.object(cinema, "ref_file_exists", return_value=True):
            b = cinema.bind_prompt(s["text"], lib=self.lib, shot=s)
        p = b["prompt"].lower()
        self.assertIn("<picture 1> belongs only to ignarok", p)
        self.assertIn("reference sheet", p)
        self.assertIn("not the filmed frame", p)
        self.assertIn("collage", p)
        self.assertIn("action / scene to film", p)


if __name__ == "__main__":
    unittest.main()
