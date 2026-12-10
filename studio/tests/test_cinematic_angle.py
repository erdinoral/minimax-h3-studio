import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import cinema


class CinematicAngleTests(unittest.TestCase):
    def test_style_word_is_not_an_angle(self):
        prompt = "[Shot 1] Live-action, cinematic Location: A hall. Action: She waits."
        self.assertEqual(cinema.resolve_cinematic_viewpoint(prompt), prompt)
        self.assertFalse(cinema.is_cinematic_angle("Live-action, cinematic"))

    def test_angle_word_draws_a_library_viewpoint(self):
        for word in ("sinematik", "Sinematik açı", "cinematic", "cinematic angle"):
            self.assertTrue(cinema.is_cinematic_angle(word), word)
        prompt = cinema.compose_h3_prompt({
            "title": "Door",
            "location": "A stone hall",
            "character": "Ada",
            "action": "Ada turns toward the door.",
            "camera_angle": "Cinematic",
            "visual_style": "Live-action, cinematic",
        })
        self.assertIn("Live-action, cinematic", prompt)
        self.assertNotIn("Viewpoint: Cinematic", prompt)
        viewpoint = prompt.split("Viewpoint: ", 1)[1].split(".", 1)[0]
        self.assertIn(viewpoint, cinema.CINEMATIC_VIEWPOINTS)

    def test_same_scene_keeps_the_same_angle(self):
        fields = {"location": "A hall", "character": "Ada", "action": "Ada waits.", "camera_angle": "Cinematic"}
        first = cinema.compose_h3_prompt(fields)
        second = cinema.compose_h3_prompt(fields)
        self.assertEqual(first, second)
        views = set()
        for action in ("Ada waits.", "Ada runs.", "The door opens.", "Rain hits the glass.", "He sits.", "She leaves.", "A bell rings.", "The fire dies."):
            prompt = cinema.compose_h3_prompt({**fields, "action": action})
            views.add(prompt.split("Viewpoint: ", 1)[1].split(".", 1)[0])
        self.assertGreater(len(views), 1)

    def test_prompt_clause_is_replaced_once(self):
        raw = "Camera: Cinematic. She stands in the hall. Live-action, cinematic."
        out = cinema.resolve_cinematic_viewpoint(raw)
        self.assertTrue(out.startswith("Viewpoint: "))
        self.assertIn("Live-action, cinematic.", out)
        self.assertNotIn("Camera: Cinematic", out)
        self.assertEqual(out, cinema.resolve_cinematic_viewpoint(out))
        lighting = "Camera: cinematic lighting, slow push."
        self.assertEqual(cinema.resolve_cinematic_viewpoint(lighting), lighting)

    def test_camera_field_cinematic_becomes_a_viewpoint(self):
        prompt = cinema.compose_h3_prompt({
            "action": "Ada waits by the door.",
            "camera": "Cinematic",
            "visual_style": "Live-action, cinematic",
        })
        self.assertIn("Viewpoint: ", prompt)
        self.assertNotIn("Camera: Cinematic", prompt)
        self.assertIn("Live-action, cinematic", prompt)

    def test_written_angle_stays(self):
        fields = {"action": "Ada waits.", "camera_angle": "eye level, looking toward Ada"}
        prompt = cinema.compose_h3_prompt(fields)
        self.assertIn("Viewpoint: eye level, looking toward Ada.", prompt)


if __name__ == "__main__":
    unittest.main()
