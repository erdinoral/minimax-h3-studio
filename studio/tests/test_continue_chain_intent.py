import unittest

from studio.lib.director import infer_continue_chain_intent


def _msgs(*lines: str) -> list[dict]:
    return [{"role": "user", "content": line} for line in lines]


class ContinueChainIntentTests(unittest.TestCase):
    def test_default_links_without_append(self):
        out = infer_continue_chain_intent(
            _msgs("Rus kız nargile içiyor, gece kulübü masasında.")
        )
        self.assertTrue(out["link_continue"])
        self.assertFalse(out["append_to_chain"])
        self.assertEqual(out["confidence"], "low")

    def test_hard_cut_disables_link(self):
        out = infer_continue_chain_intent(
            _msgs("Her shot ayrı olsun, hard cut kullan, bağımsız klipler.")
        )
        self.assertFalse(out["link_continue"])
        self.assertFalse(out["append_to_chain"])
        self.assertEqual(out["confidence"], "high")

    def test_append_to_existing_chain(self):
        out = infer_continue_chain_intent(
            _msgs("Önceki videodan devam et, zincire ekle.")
        )
        self.assertTrue(out["link_continue"])
        self.assertTrue(out["append_to_chain"])
        self.assertEqual(out["confidence"], "high")

    def test_fresh_start_blocks_append(self):
        out = infer_continue_chain_intent(
            _msgs("Sıfırdan yeni film başlat, clean start.")
        )
        self.assertTrue(out["link_continue"])
        self.assertFalse(out["append_to_chain"])

    def test_latest_user_turn_wins(self):
        out = infer_continue_chain_intent(
            _msgs(
                "Devam zinciri ile kesintisiz olsun.",
                "Aslında her shot ayrı, hard cut.",
            )
        )
        self.assertFalse(out["link_continue"])
        self.assertEqual(out["confidence"], "high")

    def test_english_seamless(self):
        out = infer_continue_chain_intent(
            _msgs("Make it seamless continuum, continue from last frame.")
        )
        self.assertTrue(out["link_continue"])
        self.assertEqual(out["confidence"], "high")

    def test_empty_messages_default(self):
        out = infer_continue_chain_intent([])
        self.assertTrue(out["link_continue"])
        self.assertFalse(out["append_to_chain"])


if __name__ == "__main__":
    unittest.main()
