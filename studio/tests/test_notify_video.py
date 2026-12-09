"""Telegram video bubbles keep the real frame size and offer a quality button."""
from __future__ import annotations

import json
import unittest

from lib.notify import video_send_form


class TelegramVideoFormTests(unittest.TestCase):
    def test_portrait_size_is_sent_with_the_quality_button(self):
        form = video_send_form(1088, 1920, "abc")
        self.assertEqual(form["width"], "1088")
        self.assertEqual(form["height"], "1920")
        rows = json.loads(form["reply_markup"])["inline_keyboard"]
        self.assertEqual([button["callback_data"] for row in rows for button in row], ["h3m:abc", "h3k:abc", "h3r:abc"])
        self.assertIn("768p", rows[0][0]["text"])
        self.assertIn("1088p", rows[0][1]["text"])
        self.assertIn("aynı ayar", rows[1][0]["text"])

    def test_missing_size_is_omitted(self):
        form = video_send_form(0, 0)
        self.assertNotIn("width", form)
        self.assertNotIn("reply_markup", form)


if __name__ == "__main__":
    unittest.main()
