import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import h3_acceleration, h3_models
from lib.comfy import DEFAULT_MODELS, REF2VA_MODELS


class FactoryDefaultTests(unittest.TestCase):
    def test_empty_slots_resolve_to_the_working_minimax_stack(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "vae").mkdir()
            (root / "vae" / h3_models.INT8_VIDEO_VAE).write_bytes(b"int8")
            settings = root / "h3_models.json"
            settings.write_text("{}", encoding="utf-8")
            with patch.object(h3_models, "MODELS_ROOT", root), patch.object(h3_models, "SETTINGS_PATH", settings):
                self.assertEqual(h3_models.load(), h3_models.factory_selection())
                fl2va = h3_models.resolve("fl2va")
                ref2va = h3_models.resolve("ref2va")
        self.assertEqual(fl2va["unet"], DEFAULT_MODELS["unet"])
        self.assertEqual(ref2va["unet"], REF2VA_MODELS["unet"])
        self.assertEqual(fl2va["clip"], "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors")
        self.assertEqual(fl2va["vae"], "minimax_h3_video_vae_fp16.safetensors")
        self.assertEqual(fl2va["audio_vae"], "minimax_h3_audio_vae_fp32.safetensors")
        self.assertNotIn("video_decoder", fl2va)
        self.assertEqual(ref2va["vae"], fl2va["vae"])

    def test_reset_writes_empty_factory_slots(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = Path(temp) / "h3_models.json"
            settings.write_text('{"vae":"minimax_h3_video_vae_int8_convrot.safetensors"}', encoding="utf-8")
            with patch.object(h3_models, "SETTINGS_PATH", settings):
                saved = h3_models.reset()
                self.assertEqual(saved, h3_models.factory_selection())
                self.assertEqual(h3_models.load()["vae"], "")
                self.assertEqual(h3_models.resolve()["vae"], DEFAULT_MODELS["vae"])

    def test_fresh_acceleration_matches_the_working_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = h3_acceleration.load_settings(Path(temp) / "missing.json")
        self.assertEqual(settings, h3_acceleration.clean_settings(h3_acceleration.FACTORY_SETTINGS))
        self.assertTrue(settings["spectrum_enabled"])
        self.assertEqual(settings["spectrum_preset"], "balanced")
        self.assertEqual(settings["spectrum_blend_weight"], 0.5)
        self.assertTrue(settings["sparse_enabled"])
        self.assertTrue(settings["sage_enabled"])
        self.assertFalse(settings["low_vram_enabled"])


if __name__ == "__main__":
    unittest.main()
