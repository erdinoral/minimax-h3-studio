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
        self.assertTrue(locked.endswith(original))
        self.assertEqual(enhance_video_ref_prompt(result, n_videos=1, role='face_swap', n_images=1), result)

    def test_other_motion_roles_and_missing_video_are_preserved(self):
        text = 'Use <Video 1> as described.'
        self.assertEqual(enhance_video_ref_prompt(text, n_videos=1, role='motion'), text)
        self.assertEqual(enhance_video_ref_prompt(text, n_videos=1, role='swap'), text)
        locked = enhance_video_ref_prompt(text, n_videos=1, role='swap', n_images=1, face_target='person on the left')
        self.assertIn('Character lock: change only the person on the left.', locked)
        self.assertIn('Leave every other person and object unchanged.', locked)
        self.assertTrue(locked.endswith(text))
        self.assertEqual(locked.count('Character lock:'), 1)
        self.assertEqual(
            enhance_video_ref_prompt(locked, n_videos=1, role='swap', n_images=1, face_target='person on the left'),
            locked,
        )
        self.assertEqual(enhance_video_ref_prompt('Portrait', n_videos=0, role='face_swap'), 'Portrait')


if __name__ == '__main__':
    unittest.main()
