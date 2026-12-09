"""Character reference roles, auto pick, fallback, Continuum per-chunk planning."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import asset_references, character_refs, continuum, look_sheets, qwen_still
from lib import h3_image


def char_asset(aid="ada", images=None):
    images = images or [
        {"file": "ada_front.png", "view_role": "front_full"},
        {"file": "ada_back.png", "view_role": "back_full"},
        {"file": "ada_face.png", "view_role": "face_close"},
    ]
    return {"id": aid, "kind": "character", "name": "Ada", "images": images}


class CharacterRefUnitTests(unittest.TestCase):
    def test_new_sheet_plan_is_three_views(self):
        views, _ = qwen_still.reference_view_plan("character")
        self.assertEqual(len(views), 3)
        self.assertEqual(look_sheets.view_count("character"), 3)
        self.assertEqual([r for r, _ in character_refs.character_view_plan()], list(character_refs.VIEW_ROLES))

    def test_h3_image_builds_three_views(self):
        g = h3_image.build_reference_views(
            kind="character", notes="hoodie", style_line="realistic",
            source_image="src.png", seed=1, width=480, height=864,
        )
        self.assertEqual(len([k for k in g if k.startswith("70_")]), 3)

    def test_choose_face_front_back(self):
        self.assertEqual(
            character_refs.choose_view_role({"blob": "", "framing": "extreme close-up on face", "angle": ""}),
            "face_close",
        )
        self.assertEqual(
            character_refs.choose_view_role({"blob": "", "framing": "full body wide shot", "angle": "front"}),
            "front_full",
        )
        self.assertEqual(
            character_refs.choose_view_role({"blob": "", "framing": "medium shot", "angle": "from behind"}),
            "back_full",
        )

    def test_manual_pref_overrides_auto(self):
        asset = char_asset()
        binding = character_refs.narrow_binding(
            {"asset_id": "ada", "view_pref": "face_close"},
            asset,
            character_refs.shot_context({"structured": {"camera_framing": "wide establishing"}}),
        )
        self.assertEqual(binding["files"], ["ada_face.png"])
        self.assertEqual(binding["resolved_view_role"], "face_close")

    def test_fallback_when_role_missing(self):
        asset = char_asset(images=[{"file": "only_front.png", "view_role": "front_full"}])
        im, reason = character_refs.pick_image_for_role(asset["images"], "face_close", fallback=True)
        self.assertEqual(im["file"], "only_front.png")
        self.assertIn("fallback", reason)

    def test_legacy_five_images_get_roles_without_delete(self):
        legacy = [{"file": f"v{i}.png"} for i in range(5)]
        tagged = character_refs.ensure_view_roles(legacy)
        self.assertEqual(len(tagged), 5)
        roles = [t.get("view_role") for t in tagged if t.get("view_role")]
        self.assertGreaterEqual(len(set(roles) & set(character_refs.VIEW_ROLES)), 3)

    def test_auto_binding_one_image_per_character(self):
        lib = {
            "film_id": "f",
            "characters": [char_asset()],
            "creatures": [],
            "vehicles": [],
            "locations": [{"id": "road", "kind": "location", "name": "Road", "images": [{"file": "road.png"}]}],
        }
        plan = asset_references.resolve(
            "Ada walks on Road.",
            [{"asset_id": "ada", "view_pref": "auto"}, {"asset_id": "road"}],
            lib,
            lambda f: True,
            shot={"structured": {"camera_framing": "close-up face", "visible_characters": "Ada"}},
        )
        self.assertEqual(plan["ref_images"], ["ada_face.png", "road.png"])
        self.assertTrue(plan["budget"]["ok"])

    def test_wide_shot_adds_the_face_still_without_replacing_the_body(self):
        lib = {"film_id": "f", "characters": [char_asset()], "creatures": [], "vehicles": [], "locations": []}
        plan = asset_references.resolve(
            "Ada walks.",
            [{"asset_id": "ada", "view_pref": "auto"}],
            lib,
            lambda f: True,
            shot={"structured": {"camera_framing": "full body wide shot"}},
        )
        self.assertEqual(plan["ref_images"], ["ada_front.png", "ada_face.png"])
        text = asset_references.prompt("Ada walks.", plan["rows"], new_scene=True)
        self.assertIn("FACIAL IDENTITY LOCK", text)
        self.assertIn("famous version", text)
        self.assertIn("Do not display, animate or transition out of", text)
        self.assertTrue(text.startswith("SCENE FROM FRAME ZERO:"))

    def test_explicit_multi_files_preserved(self):
        lib = {"film_id": "f", "characters": [char_asset()], "creatures": [], "vehicles": [], "locations": []}
        plan = asset_references.resolve(
            "Ada.",
            [{"asset_id": "ada", "files": ["ada_front.png", "ada_back.png"]}],
            lib,
            lambda f: True,
        )
        self.assertEqual(set(plan["ref_images"]), {"ada_front.png", "ada_back.png"})

    def test_continuum_per_chunk_not_broadcast(self):
        face = {"ref_images": ["ada_face.png"], "rows": [{"file": "ada_face.png", "asset": {"id": "ada", "name": "Ada"}}]}
        body = {"ref_images": ["ada_front.png"], "rows": [{"file": "ada_front.png", "asset": {"id": "ada", "name": "Ada"}}]}
        back = {"ref_images": ["ada_back.png"], "rows": [{"file": "ada_back.png", "asset": {"id": "ada", "name": "Ada"}}]}
        refs, assign = continuum.reference_plan([face, body, back])
        self.assertEqual(refs, ["ada_face.png", "ada_front.png", "ada_back.png"])
        self.assertEqual(assign["ada_face.png"], [1])
        self.assertEqual(assign["ada_front.png"], [2])
        self.assertEqual(assign["ada_back.png"], [3])
        # Align labels: section-local Picture 1 → take slot
        text = continuum.align_reference_labels("<Picture 1> is Ada face.", ["ada_face.png"], refs)
        self.assertIn("@R1", text)
        text2 = continuum.align_reference_labels("<Picture 1> is Ada body.", ["ada_front.png"], refs)
        self.assertIn("@R2", text2)

    def test_budget_message(self):
        status = character_refs.budget_status(10)
        self.assertFalse(status["ok"])
        self.assertIn("Draft resolution", status["message"])


class CharacterRefLegacyAssetTests(unittest.TestCase):
    def test_crowded_auto_defaults_to_one_each(self):
        lib = {
            "film_id": "f",
            "characters": [{
                "id": "characters", "kind": "character", "name": "Ada",
                "images": [{"file": f"characters_{i}.png"} for i in range(5)],
            }],
            "creatures": [{
                "id": "creatures", "kind": "creature", "name": "Dragon",
                "images": [{"file": f"creatures_{i}.png"} for i in range(3)],
            }],
            "locations": [{
                "id": "locations", "kind": "location", "name": "Road",
                "images": [{"file": "locations_0.png"}],
            }],
            "vehicles": [],
        }
        bindings = [{"asset_id": k, "view_pref": "auto"} for k in ("characters", "creatures", "locations")]
        plan = asset_references.resolve("Move", bindings, lib, lambda f: True, continuation=True)
        self.assertEqual(plan["ref_images"], [
            "characters_0.png", "creatures_0.png", "locations_0.png",
            "characters_2.png", "creatures_2.png",
        ])
        self.assertEqual({r["asset"]["id"] for r in plan["rows"]}, {"characters", "creatures", "locations"})


if __name__ == "__main__":
    unittest.main()
