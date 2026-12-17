import unittest
from lib import h3_image

class H3ImageViewTests(unittest.TestCase):
    def test_one_view_uses_the_original_reference(self):
        g=h3_image.build_reference_views(kind="character",notes="black hoodie",style_line="realistic",source_image="kerem.png",seed=7,width=480,height=864)
        self.assertEqual(g["25"]["class_type"],"LoadImage")
        self.assertEqual([k for k in g if k.startswith("70_")],["70_0"])
        self.assertEqual(g["view_0_text"]["inputs"]["images.image_1"],["25",0])
        self.assertIn("Full body", g["view_0_text"]["inputs"]["prompt"])
        self.assertFalse(any("Video" in n["class_type"] or "Sheet" in n["class_type"] for n in g.values()))

    def test_no_reference_saves_one_still(self):
        g=h3_image.build_reference_views(kind="character",notes="black hoodie",style_line="realistic",source_image="",seed=7,width=480,height=864)
        self.assertNotIn("70",g)
        self.assertEqual(g["70_0"]["inputs"]["images"],["60",0])
        self.assertEqual(len([n for n in g.values() if n["class_type"]=="KSampler"]),1)
        self.assertEqual(g["50"]["inputs"]["steps"],6)
