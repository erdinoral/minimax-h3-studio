import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from studio.lib import cinema, director_identity, director_phase2, film_rules


def _rain():
    return {
        "film_id": "rain-count",
        "title": "RAIN COUNT",
        "duration": 5,
        "audio": {"mode": "silent"},
        "film_rules": {"visual_language": "wet neon", "camera_axis": "stay screen left"},
        "characters": [
            {"id": "rei", "kind": "character", "name": "Rei", "notes": "short black hair", "image": "rei.png"},
            {"id": "kyo", "kind": "character", "name": "Kyo", "notes": "white fox mask", "image": "kyo.png"},
        ],
        "locations": [{"id": "roof", "kind": "location", "name": "Roof"}],
        "identities": [
            {"id": "rei", "name": "Rei", "face": "short black hair"},
            {"id": "kyo", "name": "Kyo", "face": "white fox mask"},
        ],
        "shots": [{
            "id": "rain-1",
            "mode": "t2v",
            "durationSec": 5,
            "text": "Rei faces Kyo on the roof.",
            "structured": {"character": "Rei, Kyo", "location": "Roof", "action": "Rei faces Kyo."},
        }],
    }


def _ring():
    return {
        "film_id": "night-ring",
        "title": "NIGHT RING",
        "duration": 5,
        "audio": {"mode": "silent"},
        "film_rules": {"visual_language": "hard ring light"},
        "characters": [
            {"id": "mara", "kind": "character", "name": "Mara", "notes": "braided hair"},
            {"id": "jin", "kind": "character", "name": "Jin", "notes": "red gloves"},
        ],
        "locations": [{"id": "ring", "kind": "location", "name": "Ring"}],
        "shots": [
            {
                "id": "a",
                "mode": "t2v",
                "durationSec": 5,
                "text": "Mara and Jin circle in the ring.",
                "structured": {"character": "Mara, Jin", "location": "Ring", "action": "They circle."},
            },
            {
                "id": "b",
                "mode": "continue",
                "durationSec": 5,
                "text": "Jin steps in.",
                "structured": {"character": "Mara, Jin", "location": "Ring", "action": "Jin steps in."},
            },
            {
                "id": "c",
                "mode": "continue",
                "durationSec": 5,
                "text": "Mara resets.",
                "structured": {"character": "Mara, Jin", "location": "Ring", "action": "Mara resets."},
            },
        ],
    }


class IdentityScopeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.patches = [
            patch.object(cinema, "CINEMA_FILE", root / "film.json"),
            patch.object(cinema, "LIBRARY_FILE", root / "library.json"),
            patch.object(cinema, "FILMS_DIR", root / "films"),
            patch.object(cinema, "REFS_DIR", root / "refs"),
        ]
        for item in self.patches:
            item.start()
        (root / "refs").mkdir()
        (root / "films").mkdir()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def _prompts(self, lib):
        applied = film_rules.apply(deepcopy(lib))
        return [director_identity.prompt_for_shot(shot, applied, silent=True) for shot in applied["shots"]]

    def _assert_clean(self, prompts):
        blob = "\n".join(prompts)
        for banned in ("Rei", "Kyo", "fox mask", "white fox"):
            self.assertNotIn(banned, blob)

    def test_new_film_does_not_inherit_previous_identities(self):
        cinema.save(_rain())
        fresh = cinema.new_film()
        self.assertEqual(fresh.get("identities") or [], [])
        self.assertEqual(fresh.get("characters") or [], [])
        cinema.save(_ring())
        prompts = self._prompts(cinema.load())
        self._assert_clean(prompts)
        self.assertTrue(all("Mara" in prompt and "Jin" in prompt for prompt in prompts))

    def test_copied_empty_cast_with_leftover_identities_stays_out_of_compile(self):
        leaked = _ring()
        leaked["identities"] = _rain()["identities"]
        cinema.save(_rain())
        source = cinema.load()
        cinema.save(leaked)
        prompts = self._prompts(cinema.load())
        self._assert_clean(prompts)
        review = film_rules.review(cinema.load())
        self.assertTrue(any(item.get("name") == "Rei" for item in review["identity_exclusions"]))
        again = cinema.load()
        self.assertEqual([item["name"] for item in again.get("identities") or []], ["Rei", "Kyo"])
        cinema.switch_film(source["film_id"])
        kept = cinema.load()
        self.assertEqual(kept["title"], "RAIN COUNT")
        self.assertIn("Rei", kept["shots"][0]["text"])

    def test_switch_away_and_back_keeps_each_film(self):
        cinema.save(_rain())
        rain_id = cinema.load()["film_id"]
        cinema.new_film()
        cinema.save(_ring())
        ring_id = cinema.load()["film_id"]
        cinema.switch_film(rain_id)
        self.assertIn("Rei", cinema.load()["shots"][0]["text"])
        cinema.switch_film(ring_id)
        self._assert_clean(self._prompts(cinema.load()))

    def test_explicit_empty_visible_list_adds_nobody(self):
        lib = _ring()
        lib["shots"][0]["structured"]["visible_characters"] = []
        lib["shots"][0]["structured"]["character"] = ""
        prompt = film_rules.compile_shot_prompt(lib["shots"][0], lib, index=0, silent=True)
        self.assertNotIn("IDENTITY:", prompt)
        self.assertEqual(film_rules.scene_scope(lib["shots"][0], lib)["mode"], "explicit_empty")

    def test_one_visible_actor_excludes_the_other(self):
        lib = _ring()
        lib["shots"][0]["structured"]["visible_characters"] = "Mara"
        prompt = film_rules.compile_shot_prompt(lib["shots"][0], lib, index=0, silent=True)
        self.assertIn("Mara:", prompt)
        self.assertNotIn("Jin:", prompt.split("IDENTITY:")[1].split("\n")[0])

    def test_text_character_without_a_card_uses_original_name(self):
        lib = _ring()
        lib["characters"] = [lib["characters"][0]]
        lib["identities"] = [{"id": "", "name": "Sera", "face": "silver scar"}]
        lib["shots"][0]["structured"] = {"action": "Sera waits by the ropes.", "location": "Ring"}
        lib["shots"][0]["text"] = "Sera waits by the ropes."
        scope = film_rules.scene_scope(lib["shots"][0], lib)
        self.assertEqual(scope["mode"], "inferred")
        self.assertIn("Sera", scope["visible_names"])
        prompt = film_rules.compile_shot_prompt(lib["shots"][0], lib, index=0, silent=True)
        self.assertIn("Sera", prompt)
        self.assertNotIn("Jin", prompt)

    def test_intentional_shared_reference_stays(self):
        lib = _ring()
        lib["characters"][0]["image"] = "mara.png"
        lib["characters"][1]["image"] = "jin.png"
        lib["shots"][0]["bindings"] = [{"asset_id": "mara"}, {"asset_id": "jin"}]
        lib["shots"][0]["structured"]["visible_characters"] = "Mara"
        refs = film_rules.references_for_shot(lib["shots"][0], lib)
        names = {row["name"] for row in refs}
        self.assertIn("Jin", names)

    def test_compiled_identity_block_does_not_match_itself(self):
        lib = _ring()
        lib["identities"] = _rain()["identities"] + [{"id": "mara", "name": "Mara", "face": "braided hair"}]
        lib["shots"][0]["text"] = "Mara circles alone.\n[H3 FILM DIRECTION]\nIDENTITY: Rei: stable face/identity (short black hair)\n[/H3 FILM DIRECTION]"
        lib["shots"][0]["structured"] = {"action": "Mara circles alone."}
        scope = film_rules.scene_scope(lib["shots"][0], lib)
        self.assertNotIn("Rei", scope["visible_names"])

    def test_three_alternatives_keep_foreign_cast_out(self):
        cinema.save(_rain())
        cinema.new_film()
        lib = _ring()
        cinema.save(lib)
        loaded = cinema.load()
        for mode in ("seed", "director"):
            for take in (1, 2, 3):
                copies = director_phase2.variation_shots(loaded["shots"], take, mode)
                prompts = [director_identity.prompt_for_shot(shot, loaded, silent=True) for shot in copies]
                self._assert_clean(prompts)
        self.assertEqual(cinema.load()["film_id"], loaded["film_id"])

    def test_cleanup_preview_does_not_delete_until_applied(self):
        lib = _ring()
        lib["identities"] = _rain()["identities"]
        preview = film_rules.identity_cleanup_preview(lib)
        self.assertEqual({item["name"] for item in preview["remove"]}, {"Rei", "Kyo"})
        self.assertEqual([item["name"] for item in lib["identities"]], ["Rei", "Kyo"])
        film_rules.apply_identity_cleanup(lib)
        self.assertEqual(lib["identities"], [])


if __name__ == "__main__":
    unittest.main()
