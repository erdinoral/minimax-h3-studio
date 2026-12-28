import unittest

from studio.lib import cinematic_craft as craft


class PromptRewriteIntegrityTests(unittest.TestCase):
    def test_preserve_keys_listed(self):
        self.assertIn("beats", craft.PRESERVE_REWRITE_KEYS)
        self.assertIn("opening_frame", craft.PRESERVE_REWRITE_KEYS)
        self.assertIn("ending_frame", craft.PRESERVE_REWRITE_KEYS)

    def test_integrity_keeps_identity(self):
        before = {
            "character": "Ada",
            "location": "Hall",
            "dialogue": "Merhaba",
            "beats": craft.scaffold_second_rows(5, action="stands"),
            "opening_frame": "Ada left third",
            "ending_frame": "Ada at door",
            "important": "wet sleeve",
        }
        after = dict(before)
        after["action"] = "Ada stands still"
        self.assertTrue(craft.timeline_integrity(before, after, 5)["ok"])
        after2 = dict(before)
        after2["beats"] = ""
        after2["opening_frame"] = ""
        bad = craft.timeline_integrity(before, after2, 5)
        self.assertFalse(bad["ok"])
        self.assertTrue({"beats", "opening_frame", "beats_rows"} & set(bad["lost"]))


if __name__ == "__main__":
    unittest.main()
