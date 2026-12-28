import unittest

from lib.swap_bindings import ordered_ref_images, parse_bindings, rewrite_ref_names


class SwapBindingParse(unittest.TestCase):
    def test_empty_and_single_binding_keep_the_original_image_order(self):
        self.assertEqual(parse_bindings(None, ["a.png"]), [])
        one = parse_bindings(
            [{"target_id": "f1", "target_label": "person on the left", "ref_name": "a.png"}],
            ["a.png", "b.png"],
        )
        self.assertEqual(len(one), 1)
        self.assertEqual(ordered_ref_images(one, ["a.png", "b.png"]), ["a.png", "b.png"])

    def test_two_bindings_reorder_images_to_the_target_list(self):
        bindings = parse_bindings(
            [
                {"target_id": "f2", "target_label": "person on the right", "ref_name": "b.png"},
                {"target_id": "f1", "target_label": "person on the left", "ref_name": "a.png"},
            ],
            ["a.png", "b.png"],
        )
        self.assertEqual(ordered_ref_images(bindings, ["a.png", "b.png"]), ["b.png", "a.png"])

    def test_rejects_duplicate_targets_missing_refs_and_more_than_nine(self):
        with self.assertRaises(ValueError):
            parse_bindings(
                [
                    {"target_id": "f1", "target_label": "person on the left", "ref_name": "a.png"},
                    {"target_id": "f1", "target_label": "person on the right", "ref_name": "b.png"},
                ],
                ["a.png", "b.png"],
            )
        with self.assertRaises(ValueError):
            parse_bindings(
                [{"target_id": "f1", "target_label": "person on the left", "ref_name": "missing.png"}],
                ["a.png"],
            )
        too_many = [
            {"target_id": f"f{i}", "target_label": f"person {i}", "ref_name": f"{i}.png"}
            for i in range(10)
        ]
        with self.assertRaises(ValueError):
            parse_bindings(too_many, [f"{i}.png" for i in range(10)])

    def test_crop_rename_keeps_binding_order(self):
        bindings = [
            {"target_id": "f1", "target_label": "person on the left", "ref_name": "a.png"},
            {"target_id": "f2", "target_label": "person on the right", "ref_name": "b.png"},
        ]
        rewritten = rewrite_ref_names(bindings, ["a_face.png", "b_face.png"])
        self.assertEqual([item["ref_name"] for item in rewritten], ["a_face.png", "b_face.png"])
        self.assertEqual(rewritten[0]["target_label"], "person on the left")


if __name__ == "__main__":
    unittest.main()
