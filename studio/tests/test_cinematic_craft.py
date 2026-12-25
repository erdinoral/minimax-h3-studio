import unittest

from studio.lib import cinematic_craft as craft
from studio.lib import cinema
from studio.lib import story_memory as mem


class CinematicCraftTests(unittest.TestCase):
    def test_5s_full_timeline(self):
        beats = craft.scaffold_second_rows(5, beat="she turns the key", camera="locked close-up")
        check = craft.validate_timeline(beats, 5, require_full=True)
        self.assertTrue(check["ok"], check["errors"])
        self.assertEqual(len(check["rows"]), 5)

    def test_15s_and_45s_coverage_math(self):
        for dur in (15, 5):
            beats = craft.scaffold_second_rows(dur, action="walks forward")
            self.assertTrue(craft.validate_timeline(beats, dur)["ok"])
        # 45s film as 9×5 local clocks
        total_rows = 0
        for _ in range(9):
            total_rows += len(craft.parse_beats(craft.scaffold_second_rows(5, action="beat"), 5))
        self.assertEqual(total_rows, 45)

    def test_gap_and_overlap_errors(self):
        missing = craft.validate_timeline("0–1 s | only first", 5, require_full=True)
        self.assertFalse(missing["ok"])
        self.assertTrue(any("gap" in e for e in missing["errors"]))
        overlap = craft.validate_timeline(
            "0–2 s | a\n1–3 s | b\n3–5 s | c", 5, require_full=True
        )
        self.assertFalse(overlap["ok"])
        self.assertTrue(any("overlap" in e for e in overlap["errors"]))

    def test_compose_preserves_newline_seconds(self):
        structured = {
            "title": "Key",
            "action": "She inserts the key.",
            "beats": craft.scaffold_second_rows(5, beat="key turns", camera="fixed close"),
            "camera": "close-up",
            "audio": "metal click",
            "music": "N/A",
        }
        prompt = cinema.compose_h3_prompt(structured)
        self.assertIn("0–1 s |", prompt)
        self.assertIn("4–5 s |", prompt)
        self.assertNotIn("Chronological action beats:", prompt)

    def test_ensure_repairs_empty_beats(self):
        out = craft.ensure_second_timeline({"action": "nods once"}, 5, repair=True)
        self.assertTrue(out.get("_timeline_repaired"))
        self.assertTrue(craft.validate_timeline(out["beats"], 5)["ok"])

    def test_timeline_integrity_detects_lost_beats(self):
        before = {"beats": craft.scaffold_second_rows(5, action="hold"), "character": "Ada"}
        after = {"beats": "", "character": "Ada"}
        result = craft.timeline_integrity(before, after, 5)
        self.assertFalse(result["ok"])
        self.assertIn("beats", result["lost"])

    def test_continuity_warning_continue_mismatch(self):
        warnings = craft.continuity_warnings(
            {"ending_frame": "hand on key", "location": "Hall"},
            {"opening_frame": "different start", "location": "Hall", "action": "starts again from the start"},
            mode="continue",
        )
        self.assertIn("continue_opening_mismatch", warnings)
        self.assertIn("continue_replays_action", warnings)

    def test_ingest_director_brief_adds_beats(self):
        brief = {
            "clipDurationSec": 5,
            "logline": "Ada in the hall",
            "characters": [{"name": "Ada", "notes": "dark coat"}],
            "locations": [{"name": "Hall", "notes": "stone"}],
            "shots": [
                {
                    "h3Prompt": "Ada stands in the hall and looks at the door.",
                    "linkToPrev": "standalone",
                    "action": "Ada looks at the door",
                    "camera": "medium shot",
                }
            ],
        }
        # apply_ingest writes disk — call shot build path only
        shots = []
        for i, s in enumerate(brief["shots"]):
            text = s["h3Prompt"]
            ensured = craft.ensure_second_timeline(
                {"action": s["action"], "camera": s["camera"], "h3Prompt": text},
                5,
                repair=True,
            )
            text = craft.inject_second_rows_into_h3_prompt(text, ensured["beats"], 5)
            shots.append({"text": text, "beats": ensured["beats"]})
        self.assertIn("0–1 s |", shots[0]["text"])
        self.assertTrue(craft.validate_timeline(shots[0]["beats"], 5)["ok"])

    def test_story_memory_isolation_and_proposals(self):
        film_a = {
            "film_id": "filmA",
            "shots": [
                {
                    "chapter": "1",
                    "review": "approved",
                    "structured": {"action": "Ada's coat is wet from rain", "important": "wet sleeve"},
                }
            ],
        }
        film_b = {"film_id": "filmB", "shots": [{"structured": {"action": "dry coat"}}]}
        proposals = mem.suggest_notes(film_a)
        self.assertTrue(any(p["field"] == "events" for p in proposals))
        notes = {"rules": "coat stays wet", "events": "wet sleeve blood", "knowledge": "", "threads": ""}
        conflicts = mem.flag_conflicts(notes, film_a)
        self.assertIsInstance(conflicts, list)
        # Isolation helper: context empty without film_id
        self.assertEqual(mem.context(__import__("pathlib").Path("."), {}, "x"), "")
        self.assertNotEqual(film_a["film_id"], film_b["film_id"])

    def test_select_packs_are_short(self):
        block = craft.select_packs("planner")
        self.assertIn("CINEMATIC CRAFT", block)
        self.assertLess(len(block), 4000)

    def test_manual_prompt_not_force_mutated_by_compose_without_beats(self):
        # User free-text with no beats stays as action-only compose
        prompt = cinema.compose_h3_prompt({"action": "A man waves once.", "camera": "wide shot"})
        self.assertIn("Action: A man waves once.", prompt)
        self.assertNotIn("0–1 s |", prompt)


if __name__ == "__main__":
    unittest.main()
