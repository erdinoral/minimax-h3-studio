"""Verify soundtrack preservation without loading H3 weights or rendering."""
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))

try:
    import torch
    from comfy.nested_tensor import NestedTensor
except Exception:  # pragma: no cover - ComfyUI not on path in some CI shells
    torch = None
    NestedTensor = None

NODE = ROOT / "studio/comfy_nodes/h3_soundtrack/__init__.py"


@unittest.skipUnless(torch is not None and NestedTensor is not None and NODE.is_file(),
                     "ComfyUI NestedTensor / soundtrack node unavailable")
class SoundtrackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("soundtrack", NODE)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_starting_frame_and_soundtrack_do_not_overwrite_each_other(self):
        import textwrap
        sys.path.insert(0, str(ROOT / "studio"))
        from lib.comfy import add_h3_first_frame_guide
        graph = {"104": {"class_type": "MiniMaxH3ReferenceToVideo"},
                 "16": {"inputs": {"conditioning": ["104", 0]}},
                 "14": {"inputs": {"latent_image": ["104", 1]}}}
        add_h3_first_frame_guide(graph, "character.png")
        source = (ROOT / "studio/server.py").read_text(encoding="utf-8")
        block = source.split('prompt["460"] =', 1)[1].split("        elif mode ==", 1)[0]
        exec(textwrap.dedent('                prompt["460"] =' + block),
             {"prompt": graph, "audio_name": "vocals.wav"})
        self.assertEqual(graph["451"]["class_type"], "MiniMaxH3AddGuide")
        self.assertEqual(graph["16"]["inputs"]["conditioning"], ["451", 0])
        self.assertEqual(graph["461"]["inputs"]["latent"], ["104", 1])
        self.assertEqual(graph["14"]["inputs"]["latent_image"], ["461", 0])

    def test_generated_output_wins_over_uploaded_reference(self):
        sys.path.insert(0, str(ROOT / "studio"))
        from lib.comfy import ComfyClient
        uploaded = {"filename": "reference.mp4", "type": "input"}
        generated = {"filename": "generated.mp4", "type": "output"}
        outputs = {"load": {"videos": [uploaded]}, "save": {"videos": [generated]}}
        self.assertEqual(ComfyClient.extract_video_meta(outputs), generated)
        self.assertIsNone(ComfyClient.extract_video_meta({"load": {"videos": [uploaded]}}))

    def test_preserves_audio_and_video_guide(self):
        class FakeVAE:
            audio_sample_rate = 32000

            def encode(self, waveform):
                self.waveform = waveform
                return torch.full((1, 32, 2, waveform.shape[1] // 800), 0.25)

        video = torch.zeros(1, 24, 2, 2, 2)
        audio = torch.zeros(1, 32, 2, 40)
        guide = torch.ones_like(video)
        guide[:, :, 0] = 0
        latent = {"samples": NestedTensor((video, audio)), "noise_mask": NestedTensor((guide, torch.ones_like(audio)))}
        vae = FakeVAE()
        result, = self.module.H3StudioSoundtrack().condition(
            latent, {"waveform": torch.ones(1, 1, 16000), "sample_rate": 32000}, vae)
        v, a = result["samples"].unbind()
        vm, am = result["noise_mask"].unbind()
        self.assertIs(v, video)
        self.assertTrue(torch.equal(vm, guide))
        self.assertTrue(torch.all(am == 0))
        self.assertTrue(torch.all(a == .25))
        self.assertEqual(vae.waveform.shape, (1, 32000, 2))
        self.assertTrue(torch.all(vae.waveform[:, 16000:] == 0))
        self.assertTrue(torch.all(latent["samples"].unbind()[1] == 0))

    def test_trims_long_audio(self):
        class FakeVAE:
            audio_sample_rate = 32000

            def encode(self, waveform):
                self.waveform = waveform
                return torch.full((1, 32, 2, waveform.shape[1] // 800), 0.25)

        latent = {"samples": NestedTensor((torch.zeros(1, 24, 2, 2, 2), torch.zeros(1, 32, 2, 40)))}
        vae = FakeVAE()
        self.module.H3StudioSoundtrack().condition(
            latent, {"waveform": torch.ones(1, 2, 64000), "sample_rate": 32000}, vae)
        self.assertEqual(vae.waveform.shape[1], 32000)

    def test_rejects_non_h3_latent(self):
        class FakeVAE:
            audio_sample_rate = 32000

            def encode(self, waveform):
                return torch.zeros(1, 32, 2, 1)

        with self.assertRaises(ValueError):
            self.module.H3StudioSoundtrack().condition({"samples": torch.zeros(1, 4, 2, 2)}, {}, FakeVAE())


if __name__ == "__main__":
    unittest.main()
