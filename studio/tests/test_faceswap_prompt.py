import unittest

from lib.comfy import enhance_video_ref_prompt


class FaceSwapPromptTest(unittest.TestCase):
    def test_tagged_prompt_still_receives_timeline_lock(self):
        original = 'Edit <Video 1>. Replace only the man on the left using <Picture 1>.'
        result = enhance_video_ref_prompt(original, n_videos=1, role='face_swap', n_images=1)
        self.assertIn('Source timeline lock:', result)
        self.assertIn('sole edited region', result)
        self.assertIn('Preserve the source hairstyle', result)
        self.assertIn('<Picture 1> supplies facial identity only', result)
        self.assertIn('Preserve the source audio and its synchronization', result)
        for word in ('explosion', 'flames', 'smoke', 'debris'):
            self.assertNotIn(word, result.lower())
        self.assertNotIn("Face lock:", result)
        self.assertTrue(result.endswith(original))
        locked = enhance_video_ref_prompt(original, n_videos=1, role='face_swap', n_images=1, face_target='person on the left')
        self.assertIn('Face lock: change only the person on the left.', locked)
        self.assertIn('do not draw a face onto the back of the head', locked)
        self.assertIn('Keep the selected person\'s head facing the same direction as in the source.', locked)
        self.assertIn('Do not apply the reference identity to any other person.', locked)
        self.assertTrue(locked.endswith(original))
        self.assertEqual(enhance_video_ref_prompt(result, n_videos=1, role='face_swap', n_images=1), result)

    def test_other_motion_roles_and_missing_video_are_preserved(self):
        text = 'Use <Video 1> as described.'
        self.assertEqual(enhance_video_ref_prompt(text, n_videos=1, role='motion'), text)
        swapped = enhance_video_ref_prompt(text, n_videos=1, role='swap', n_images=1)
        self.assertIn('Source timeline lock:', swapped)
        self.assertIn('<Picture 1> supplies that character\'s face, hair, clothing and body only', swapped)
        self.assertIn('All scene, background, camera, framing, pose, motion and timing come from <Video 1>', swapped)
        self.assertIn('Do not copy <Picture 1>\'s background, room, camera or composition', swapped)
        self.assertNotIn('Preserve the source hairstyle', swapped)
        self.assertTrue(swapped.endswith(text))
        self.assertEqual(enhance_video_ref_prompt(swapped, n_videos=1, role='swap', n_images=1), swapped)
        locked = enhance_video_ref_prompt(text, n_videos=1, role='swap', n_images=1, face_target='person on the left')
        self.assertIn('Source timeline lock:', locked)
        self.assertIn('Character lock: change only the person on the left.', locked)
        self.assertIn('Leave every other person and object unchanged.', locked)
        self.assertTrue(locked.endswith(text))
        self.assertEqual(locked.count('Character lock:'), 1)
        self.assertEqual(locked.count('Source timeline lock:'), 1)
        self.assertEqual(
            enhance_video_ref_prompt(locked, n_videos=1, role='swap', n_images=1, face_target='person on the left'),
            locked,
        )
        self.assertEqual(enhance_video_ref_prompt('Portrait', n_videos=0, role='face_swap'), 'Portrait')
        self.assertEqual(enhance_video_ref_prompt('Portrait', n_videos=0, role='swap'), 'Portrait')

    def test_one_binding_keeps_the_single_face_contract(self):
        original = 'Edit <Video 1>.'
        one = [{'target_id': 'f1', 'target_label': 'person on the left', 'ref_name': 'a.png'}]
        locked = enhance_video_ref_prompt(
            original, n_videos=1, role='face_swap', n_images=1,
            face_target='person on the left', swap_bindings=one,
        )
        self.assertIn('Change only the selected person\'s facial identity', locked)
        self.assertIn('<Picture 1> supplies facial identity only', locked)
        self.assertIn('Face lock: change only the person on the left.', locked)
        self.assertNotIn('listed faces', locked)

    def test_two_face_bindings_map_each_picture_and_keep_unlisted_faces(self):
        original = 'Edit <Video 1>.'
        bindings = [
            {'target_id': 'f1', 'target_label': 'person on the left', 'ref_name': 'a.png'},
            {'target_id': 'f2', 'target_label': 'person on the right', 'ref_name': 'b.png'},
        ]
        result = enhance_video_ref_prompt(
            original, n_videos=1, role='face_swap', n_images=2, swap_bindings=bindings,
        )
        self.assertIn('<Picture 1> supplies facial identity only for the person on the left.', result)
        self.assertIn('<Picture 2> supplies facial identity only for the person on the right.', result)
        self.assertIn('Leave every other face unchanged.', result)
        self.assertIn('Preserve every unlisted person\'s identity and actions.', result)
        self.assertIn('do not draw a face onto the back of the head', result)
        self.assertIn('Do not apply any listed identity to an unlisted person.', result)
        self.assertNotIn('to the face in <Picture 1>, <Picture 2>', result)
        self.assertNotIn('Face lock: change only the person on the left.', result)
        self.assertTrue(result.endswith(original))
        self.assertEqual(
            enhance_video_ref_prompt(result, n_videos=1, role='face_swap', n_images=2, swap_bindings=bindings),
            result,
        )

    def test_two_character_bindings_lock_only_the_listed_people(self):
        text = 'Use <Video 1> as described.'
        bindings = [
            {'target_id': 'f1', 'target_label': 'person on the left', 'ref_name': 'full-a.png'},
            {'target_id': 'f2', 'target_label': 'person on the right', 'ref_name': 'full-b.png'},
        ]
        locked = enhance_video_ref_prompt(text, n_videos=1, role='swap', n_images=2, swap_bindings=bindings)
        self.assertIn('Source timeline lock:', locked)
        self.assertIn('Each listed Picture supplies that character\'s face, hair, clothing and body only', locked)
        self.assertIn('Do not copy any Picture\'s background, room, camera or composition', locked)
        self.assertIn('Character lock: Change only the person on the left using <Picture 1>.', locked)
        self.assertIn('Change only the person on the right using <Picture 2>.', locked)
        self.assertIn('Leave every other person and object unchanged.', locked)
        self.assertNotIn('change only the person on the left.', locked)
        self.assertTrue(locked.endswith(text))
        self.assertEqual(
            enhance_video_ref_prompt(locked, n_videos=1, role='swap', n_images=2, swap_bindings=bindings),
            locked,
        )

    def test_background_picture_keeps_motion_and_is_not_a_face(self):
        original = 'Edit <Video 1>.'
        face = enhance_video_ref_prompt(
            original, n_videos=1, role='face_swap', n_images=2, background_picture=2,
        )
        self.assertIn('<Picture 1> supplies facial identity only', face)
        self.assertNotIn('<Picture 1>, <Picture 2> supplies facial identity only', face)
        self.assertIn('Background lock: replace only the background with the environment shown in <Picture 2>.', face)
        self.assertIn('The selected face and the background are the edited regions.', face)
        self.assertNotIn('Preserve the source background', face)
        self.assertNotIn('sole edited region', face)
        self.assertEqual(
            enhance_video_ref_prompt(face, n_videos=1, role='face_swap', n_images=2, background_picture=2),
            face,
        )
        swap = enhance_video_ref_prompt(
            'Use <Video 1> as described.', n_videos=1, role='swap', n_images=2,
            face_target='person on the left', background_picture=2,
        )
        self.assertIn('Source timeline lock:', swap)
        self.assertIn('All camera, framing, pose, motion and timing come from <Video 1>', swap)
        self.assertNotIn('All scene, background, camera, framing, pose, motion and timing come from <Video 1>', swap)
        self.assertIn('Background lock:', swap)
        self.assertIn('<Picture 2>', swap)
        self.assertNotIn('Keep its scene, background', swap)
        motion = enhance_video_ref_prompt(
            'A person walks forward.', n_videos=1, role='motion', n_images=1, background_picture=1,
        )
        self.assertIn('Background lock: replace only the background with the environment shown in <Picture 1>.', motion)
        self.assertIn('Keep their action and framing', motion)


if __name__ == '__main__':
    unittest.main()
