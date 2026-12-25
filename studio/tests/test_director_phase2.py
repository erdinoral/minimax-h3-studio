import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio.lib import cinema, director_identity, director_phase2, film_rules

ROOT = Path(__file__).resolve().parents[1]


def _film():
    return {
        "film_id": "phase2",
        "duration": 5,
        "director_refs_enabled": True,
        "reference_mode": "separate",
        "take_count": 1,
        "pilot": {"seconds": 10, "status": "idle"},
        "characters": [
            {
                "id": "hero",
                "kind": "character",
                "name": "Swordsman",
                "notes": "narrow dark eyes, pale face, travel coat",
                "image": "hero-card.png",
                "director_refs": [
                    {"role": "front_full", "file": "hero-full.png"},
                    {"role": "face_front", "file": "hero-face.png"},
                    {"role": "face_45", "file": "hero-45.png"},
                    {"role": "face_profile", "file": "hero-profile.png"},
                    {"role": "costume", "file": "hero-coat.png"},
                    {"role": "accessory", "file": "hero-sword.png"},
                ],
            },
            {
                "id": "other",
                "kind": "character",
                "name": "Innkeeper",
                "notes": "round face",
                "director_refs": [{"role": "face_front", "file": "inn-face.png"}],
            },
        ],
        "locations": [{
            "id": "yard",
            "kind": "location",
            "name": "Yard",
            "notes": "snow yard, one warm slit",
            "director_refs": [
                {"role": "location", "file": "yard.png"},
                {"role": "light", "file": "yard-light.png"},
            ],
        }],
        "shots": [
            {
                "id": "open",
                "mode": "t2v",
                "durationSec": 5,
                "text": "Swordsman walks the yard.",
                "structured": {"character": "Swordsman", "location": "Yard"},
            },
            {
                "id": "coat",
                "mode": "continue",
                "durationSec": 5,
                "text": "Swordsman changes into a dark coat.",
                "structured": {"character": "Swordsman", "location": "Yard"},
                "entry_state": {"hero": {"wardrobe": "dark coat"}},
                "selected_job": "take-b",
            },
            {
                "id": "inn",
                "mode": "t2v",
                "durationSec": 5,
                "text": "The innkeeper waits inside.",
                "structured": {"character": "Innkeeper", "location": "Inn"},
            },
        ],
    }


class DirectorPhase2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.refs = root / "refs"
        self.refs.mkdir()
        self.patches = [
            patch.object(cinema, "CINEMA_FILE", root / "film.json"),
            patch.object(cinema, "LIBRARY_FILE", root / "library.json"),
            patch.object(cinema, "FILMS_DIR", root / "films"),
            patch.object(cinema, "REFS_DIR", self.refs),
            patch.object(cinema, "_archive_film"),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.tmp.cleanup()

    def _png(self, name):
        from PIL import Image
        path = self.refs / name
        Image.new("RGB", (32, 32), (40, 40, 40)).save(path)
        return path

    def test_reference_pack_covers_character_and_place_roles(self):
        jobs = director_phase2.reference_jobs_for_asset(_film()["characters"][0], "character")
        self.assertEqual([job["role"] for job in jobs], [role for role, _ in director_phase2.CHARACTER_ROLES])
        self.assertTrue(all("IDENTITY LOCK" in job["prompt"] for job in jobs if job["role"] != "front_full" and job["role"] != "accessory"))
        place = director_phase2.reference_jobs_for_asset(_film()["locations"][0], "location")
        self.assertEqual([job["role"] for job in place], ["location", "light"])
        plan = director_phase2.plan_references(_film())
        self.assertFalse(plan["sheet_as_first_frame"])
        hero_missing = [job["role"] for job in plan["missing"] if job["asset_id"] == "hero"]
        yard_missing = [job["role"] for job in plan["missing"] if job["asset_id"] == "yard"]
        self.assertEqual(hero_missing, [])
        self.assertEqual(yard_missing, [])
        self.assertTrue(any(job["asset_id"] == "other" and job["missing"] for job in plan["jobs"]))

    def test_scene_uses_only_visible_cast_and_states_roles(self):
        lib = _film()
        rows = director_phase2.shot_reference_rows(lib["shots"][0], lib)
        names = {row["name"] for row in rows}
        self.assertEqual(names, {"Swordsman", "Yard"})
        block = director_phase2.prompt_reference_block(lib["shots"][0], lib)
        self.assertIn("face_front", block)
        self.assertIn("keep this face even if the costume changed", block)
        coat = director_phase2.prompt_reference_block(lib["shots"][1], lib)
        self.assertIn("current wardrobe only", coat)
        lib["reference_mode"] = "sheet"
        sheet = director_phase2.prompt_reference_block(lib["shots"][0], lib)
        self.assertIn("PANEL 1:", sheet)
        self.assertIn("not the first frame", sheet)

    def test_numbered_sheet_is_not_a_first_frame(self):
        for name in ("hero-full.png", "hero-face.png", "yard.png"):
            self._png(name)
        lib = _film()
        lib["reference_mode"] = "sheet"
        rows = [row for row in director_phase2.shot_reference_rows(lib["shots"][0], lib) if row["file"] in {"hero-full.png", "hero-face.png", "yard.png"}]
        dest = self.refs / "h3_refsheet_open.png"
        composed = director_phase2.compose_numbered_sheet(rows, dest, self.refs)
        self.assertTrue(dest.is_file())
        self.assertFalse(composed["first_frame"])
        self.assertEqual(composed["panels"][0]["panel"], 1)
        plan = director_phase2.merge_production_refs(
            lib["shots"][0], lib, {"ref_images": []}, self.refs
        )
        self.assertFalse(plan["sheet_as_first_frame"])
        self.assertIn("h3_refsheet_open.png", plan["ref_images"])
        self.assertNotEqual(lib["shots"][0].get("first_frame_name"), "h3_refsheet_open.png")

    def test_pilot_waits_for_approval_and_skips_finished_work(self):
        lib = _film()
        self.assertEqual(director_phase2.pilot_shot_ids(lib), ["open", "coat"])
        first = director_phase2.pilot_gate(lib, lib["shots"], [])
        self.assertEqual([shot["id"] for shot in first["shots"]], ["open", "coat"])
        busy = director_phase2.pilot_gate(lib, lib["shots"], [
            {"shot_id": "open", "status": "running"},
            {"shot_id": "coat", "status": "queued"},
        ])
        self.assertTrue(busy["busy"])
        self.assertFalse(busy["hold"])
        done = [
            {"id": "a", "shot_id": "open", "status": "done"},
            {"id": "b", "shot_id": "coat", "status": "done"},
        ]
        hold = director_phase2.pilot_gate(lib, lib["shots"], done)
        self.assertTrue(hold["hold"])
        self.assertEqual(hold["status"], "awaiting_approval")
        later_only = director_phase2.pilot_gate(_film(), [_film()["shots"][2]], [])
        self.assertEqual(later_only["shots"], [])
        self.assertTrue(later_only["busy"])
        director_phase2.approve_pilot(lib)
        after = director_phase2.pilot_gate(lib, lib["shots"], done)
        self.assertFalse(after["hold"])
        self.assertEqual([shot["id"] for shot in after["shots"]], ["open", "coat", "inn"])
        self.assertEqual(director_phase2.takes_needed(lib["shots"][0], done, 1), 0)
        self.assertEqual(director_phase2.takes_needed(lib["shots"][2], done, 1), 1)

    def test_selected_take_is_the_continue_source(self):
        previous = {"id": "coat", "selected_job": "take-b"}
        jobs = [
            {"id": "take-a", "shot_id": "coat", "status": "done", "created_at": 1},
            {"id": "take-b", "shot_id": "coat", "status": "done", "created_at": 2},
        ]
        self.assertEqual(director_phase2.selected_continue_source(previous, jobs), "take-b")
        self.assertEqual(director_phase2.clean_take_count(9), 3)
        self.assertEqual(director_phase2.clean_take_count(None), 1)

    def test_save_export_and_old_prompt_stay_intact(self):
        cinema.save(_film())
        loaded = cinema.load()
        self.assertTrue(loaded["director_refs_enabled"])
        self.assertEqual(loaded["pilot"]["seconds"], 10)
        self.assertEqual(loaded["characters"][0]["director_refs"][1]["role"], "face_front")
        exported = cinema.export_project_json()
        self.assertEqual(exported["take_count"], 1)
        cinema.import_project_json(exported, new_film=True)
        again = cinema.load()
        self.assertEqual(again["reference_mode"], "separate")
        old = {
            "characters": [{"id": "albedo", "kind": "character", "name": "Albedo", "voice": "soft"}],
            "locations": [],
            "shots": [{"id": "one", "text": "Albedo looks up.", "structured": {"character": "Albedo", "action": "Albedo looks up."}}],
        }
        prompt = director_identity.prompt_for_shot(old["shots"][0], old)
        self.assertNotIn("REFERENCES:", prompt)
        self.assertFalse(film_rules.direction_active(old))

    def test_enabled_prompt_reaches_director_request(self):
        lib = _film()
        prompt = director_identity.prompt_for_shot(lib["shots"][0], lib)
        self.assertIn("Swordsman as face_front", prompt)
        self.assertNotIn("Innkeeper", prompt)


class FakeProducer(unittest.TestCase):
    def test_fake_producer_queues_only_unfinished_pilot_then_holds(self):
        lib = _film()
        queued = []

        def produce(jobs):
            gate = director_phase2.pilot_gate(lib, lib["shots"], jobs)
            if gate["hold"] or gate.get("busy"):
                return gate
            for shot in gate["shots"]:
                if director_phase2.takes_needed(shot, jobs, lib["take_count"]) <= 0:
                    continue
                queued.append(shot["id"])
                jobs.append({"id": "job-" + shot["id"], "shot_id": shot["id"], "status": "done"})
            return director_phase2.pilot_gate(lib, lib["shots"], jobs)

        jobs = []
        first = produce(jobs)
        self.assertEqual(queued, ["open", "coat"])
        self.assertTrue(first["hold"])
        second = produce(jobs)
        self.assertTrue(second["hold"])
        self.assertEqual(queued, ["open", "coat"])
        director_phase2.approve_pilot(lib)
        produce(jobs)
        self.assertEqual(queued, ["open", "coat", "inn"])


if __name__ == "__main__":
    unittest.main()
