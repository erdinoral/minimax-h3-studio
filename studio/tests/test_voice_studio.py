"""Voice hub catalog and library checks. Does not call Edge TTS, RVC, live Studio or Comfy."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
import wave
from pathlib import Path

STUDIO = Path(__file__).resolve().parents[1]


class VoiceStudioTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name)
        os.environ["H3_AKIFACTORY_ROOT"] = str(self.data / "missing-aki")

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("H3_AKIFACTORY_ROOT", None)

    def test_catalog_keeps_narrators_when_runtime_is_absent(self):
        from lib import voice_studio
        catalog = voice_studio.catalog()
        self.assertIn("tr", catalog["edge"])
        self.assertIn("pl", catalog["edge"])
        self.assertFalse(catalog["engines"]["edge"]["ready"])
        self.assertEqual(catalog["source"], "builtin")

    def test_preset_and_clip_roundtrip(self):
        from lib import voice_studio
        preset = voice_studio.save_preset(self.data, {
            "name": "Belgesel", "language": "tr", "engine": "edge",
            "voice": "tr-TR-AhmetNeural-Male", "rate": 1, "pitch": 0,
        })
        self.assertEqual(voice_studio.list_presets(self.data)[0]["id"], preset["id"])
        wav = self.data / "clip.wav"
        with wave.open(str(wav), "w") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(32000)
            handle.writeframes(b"\x00\x00" * 320)
        clip = voice_studio.remember_clip(self.data, wav, {"name": "Ahmet", "language": "tr", "engine": "edge"})
        self.assertTrue(voice_studio.clip_file(self.data, clip["id"]).is_file())
        voice_studio.delete_clip(self.data, clip["id"])
        self.assertEqual(voice_studio.list_clips(self.data), [])
        saved = json.loads((self.data / "voice_library" / "presets.json").read_text(encoding="utf-8"))
        self.assertEqual(saved[0]["name"], "Belgesel")


if __name__ == "__main__":
    unittest.main()
