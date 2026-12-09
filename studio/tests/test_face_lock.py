import unittest

import numpy as np

from lib.face_crop import _face_signature, _identity_score, assign_places, merge_same_person


class FaceLockPlacesTest(unittest.TestCase):
    def test_left_and_right_stay_distinct(self):
        placed = assign_places([
            {"id": "f1", "nx": 0.2, "ny": 0.4, "area": 100},
            {"id": "f2", "nx": 0.8, "ny": 0.4, "area": 80},
        ])
        labels = {item["id"]: item["label"] for item in placed}
        self.assertEqual(labels["f1"], "person on the left")
        self.assertEqual(labels["f2"], "person on the right")

    def test_two_people_on_the_same_side_split_by_height(self):
        placed = assign_places([
            {"id": "f1", "nx": 0.2, "ny": 0.3, "area": 90},
            {"id": "f2", "nx": 0.25, "ny": 0.7, "area": 90},
        ])
        labels = {item["id"]: (item["label"], item["code"]) for item in placed}
        self.assertEqual(labels["f1"], ("higher person on the left", "higher-left"))
        self.assertEqual(labels["f2"], ("lower person on the left", "lower-left"))

    def test_same_height_uses_size(self):
        placed = assign_places([
            {"id": "f1", "nx": 0.5, "ny": 0.45, "area": 40},
            {"id": "f2", "nx": 0.55, "ny": 0.48, "area": 120},
        ])
        labels = {item["id"]: item["code"] for item in placed}
        self.assertEqual(labels["f2"], "larger-center")
        self.assertEqual(labels["f1"], "smaller-center")


def _portrait(hair, skin, shift=0):
    image = np.zeros((160, 160, 3), np.uint8)
    image[:] = (190, 150, 110)
    image[20:72, 40 + shift:120 + shift] = hair
    image[72:140, 48:112] = skin
    return image


class FaceIdentityTest(unittest.TestCase):
    def test_close_up_and_profile_of_one_person_merge(self):
        dark = (18, 18, 18)
        skin = (70, 110, 170)
        close = {**_face_signature(_portrait(dark, skin)), "frame": 0, "nx": 0.7, "ny": 0.4, "area": 200}
        far = {**_face_signature(_portrait(dark, skin, shift=-12)), "frame": 40, "nx": 0.78, "ny": 0.42, "area": 60}
        other = {**_face_signature(_portrait((235, 235, 235), skin)), "frame": 40, "nx": 0.2, "ny": 0.4, "area": 90}
        self.assertGreaterEqual(_identity_score(close, far), 0.62)
        self.assertLess(_identity_score(close, other), 0.62)
        merged = merge_same_person([{"hits": [close]}, {"hits": [far]}, {"hits": [other]}])
        self.assertEqual(len(merged), 2)

    def test_two_people_in_one_frame_stay_separate(self):
        dark = (18, 18, 18)
        skin = (70, 110, 170)
        left = {**_face_signature(_portrait(dark, skin)), "frame": 3, "nx": 0.25, "ny": 0.4, "area": 100}
        right = {**_face_signature(_portrait(dark, skin, shift=8)), "frame": 3, "nx": 0.75, "ny": 0.4, "area": 100}
        merged = merge_same_person([{"hits": [left]}, {"hits": [right]}])
        self.assertEqual(len(merged), 2)


if __name__ == "__main__":
    unittest.main()
