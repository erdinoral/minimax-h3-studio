import unittest
from lib import h3_image

class H3ImageViewTests(unittest.TestCase):
    def test_three_separate_views_share_original_reference(self):
        g=h3_image.build_reference_views(kind="character",notes="black hoodie",style_line="realistic",source_image="kerem.png",seed=7,width=480,height=864)
        self.assertEqual(g["25"]["class_type"],"LoadImage")
        self.assertEqual(len([k for k in g if k.startswith("70_")]),3)
        for i in range(3):
            self.assertEqual(g[f"view_{i}_text"]["inputs"]["images.image_1"],["25",0])
        # face_close is the last of the three canonical roles
        self.assertIn("head-and-shoulders", g["view_2_text"]["inputs"]["prompt"])
        self.assertNotIn("Keep the entire subject", g["view_2_text"]["inputs"]["prompt"])
        self.assertFalse(any("Video" in n["class_type"] or "Sheet" in n["class_type"] for n in g.values()))

    def test_no_reference_creates_one_shared_anchor_before_views(self):
        g=h3_image.build_reference_views(kind="character",notes="black hoodie",style_line="realistic",source_image="",seed=7,width=480,height=864)
        self.assertEqual(g["25"]["inputs"]["image"],["60",0])
        self.assertNotIn("70",g)
        self.assertEqual(len([k for k in g if k.startswith("70_")]),3)
        self.assertEqual(g["50"]["inputs"]["steps"],6)
