import unittest

from studio.lib import cinematic_craft as craft
from studio.lib import cinema_planner
from studio.lib import director
from studio.lib import director_plan


EXAMPLE = {
    "alarm": [
        "0–0.25 s | eyes open after the alarm",
        "0.25–1 s | calm rise from the bed",
        "1–3 s | enter the adjacent bathroom",
        "3–5 s | the bathroom door closes",
    ],
    "exit": [
        "0–1 s | the same door opens from inside",
        "1–2 s | the character steps out and yawns",
        "2–4 s | two normal steps into the kitchen on the right",
        "4–5 s | the machine starts",
    ],
    "egg": [
        "0–2 s | an egg is cracked into a separate pan",
        "2–5 s | the pan stays on the heat",
    ],
}


class DirectorPlaybackMotionTests(unittest.TestCase):
    def test_craft_separates_edit_tempo_from_actor_speed(self):
        for task in ("planner", "director", "rewrite"):
            pack = craft.select_packs(task)
            self.assertIn("edit tempo", pack.lower())
            self.assertIn("actor speed", pack.lower())
            self.assertIn("fast montage", pack.lower())

    def test_planner_director_and_rewrite_prompts_carry_the_rule(self):
        planner = cinema_planner.planning_messages({}, {}, "A quiet morning.", 1, 5, "en")
        system = planner[0]["content"].lower()
        self.assertIn("edit tempo", system)
        director_text = director.system_prompt().lower()
        self.assertIn("actor speed", director_text)
        messages, _compiled = director_plan.build_messages(
            "to_h3", "scene", {"duration": 5}, "Calm rise after the alarm.", "en",
        )
        self.assertIn("fast montage", messages[0]["content"].lower())

    def test_conflicts_are_reported_without_hardcoded_scene_names(self):
        source = "She rises calmly and walks to the next room."
        rewritten = "Fast montage, so she runs to the next room."
        report = craft.motion_conflicts(source, rewritten, request=source)
        self.assertTrue(report["conflicts"])
        self.assertIn("run", " ".join(report["conflicts"]).lower())
        kept = craft.motion_conflicts(
            "She runs to the door.",
            "She runs to the door and looks back.",
            request="She runs to the door.",
        )
        self.assertFalse(kept["conflicts"])

    def test_second_rows_keep_place_entry_direction_and_result(self):
        rows = "\n".join(EXAMPLE["alarm"] + EXAMPLE["exit"] + EXAMPLE["egg"])
        check = craft.continuity_rows_ok(rows)
        self.assertTrue(check["ok"], check)
        broken = (
            rows.replace("adjacent bathroom", "somewhere")
            .replace("kitchen on the right", "kitchen")
            .replace(" from inside", "")
            .replace(" on the right", "")
        )
        missing = craft.continuity_rows_ok(broken)
        self.assertFalse(missing["ok"])

    def test_three_angles_keep_the_same_event_order(self):
        angles = []
        for camera in ("wide from the doorway", "close on the hands", "profile from the left"):
            angles.append({
                "camera": camera,
                "events": [
                    "eyes open",
                    "calm rise",
                    "enter bathroom",
                    "door closes",
                    "door opens from inside",
                    "exit and yawn",
                    "two normal steps to the kitchen",
                    "machine starts",
                    "egg into a separate pan",
                ],
            })
        self.assertEqual(angles[0]["events"], angles[1]["events"])
        self.assertEqual(angles[1]["events"], angles[2]["events"])
        order = craft.event_order_conflicts(angles)
        self.assertEqual(order, [])
        angles[2]["events"] = list(reversed(angles[2]["events"]))
        self.assertTrue(craft.event_order_conflicts(angles))


if __name__ == "__main__":
    unittest.main()
