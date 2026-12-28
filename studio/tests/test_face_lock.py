import unittest

import numpy as np

from lib.face_crop import (
    _appearance_close,
    _face_signature,
    _identity_score,
    assign_places,
    face_is_visible,
    merge_same_person,
)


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

    def test_similar_faces_with_different_skin_stay_separate(self):
        shared = _face_signature(_portrait((18, 18, 18), (70, 110, 170)))
        first = {**shared, "skin": np.array([14.0, 148.0, 120.0], np.float32), "frame": 1, "nx": 0.24, "ny": 0.4, "area": 180}
        second = {**shared, "skin": np.array([78.0, 110.0, 100.0], np.float32), "frame": 8, "nx": 0.42, "ny": 0.4, "area": 190}
        self.assertFalse(_appearance_close(first, second))
        merged = merge_same_person([{"hits": [first]}, {"hits": [second]}])
        self.assertEqual(len(merged), 2)


def _yunet(box, landmarks, score=0.9):
    x, y, w, h = box
    flat = [x, y, w, h]
    for point in landmarks:
        flat.extend(point)
    flat.append(score)
    return flat


class FaceVisibilityTest(unittest.TestCase):
    def test_frontal_landmarks_count_as_a_visible_face(self):
        face = _yunet(
            (10, 10, 80, 100),
            [(30, 40), (70, 40), (50, 60), (34, 84), (66, 84)],
        )
        self.assertTrue(face_is_visible(face))

    def test_collapsed_landmarks_are_not_a_visible_face(self):
        face = _yunet(
            (10, 10, 80, 100),
            [(48, 50), (52, 51), (50, 52), (49, 53), (51, 53)],
        )
        self.assertFalse(face_is_visible(face))

    def test_eyes_below_the_mouth_are_not_a_visible_face(self):
        face = _yunet(
            (10, 10, 80, 100),
            [(30, 84), (70, 84), (50, 70), (34, 40), (66, 40)],
        )
        self.assertFalse(face_is_visible(face))


if __name__ == "__main__":
    unittest.main()
