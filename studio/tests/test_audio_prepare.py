import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
import wave
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.audio_prepare import prepare_audio


class PrepareTests(unittest.TestCase):
    def test_resample_split_and_keep_final_samples(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "original.wav"
            with wave.open(str(source), "wb") as output:
                output.setparams((1, 2, 44100, 0, "NONE", "not compressed"))
                output.writeframes(b"\x30\x10" * (44100 * 17))
            original_hash = hashlib.sha256(source.read_bytes()).digest()
            result = prepare_audio(source, folder, 8, "original.wav")
            self.assertEqual([s["duration"] for s in result["segments"]], [8, 8, 1])
            self.assertEqual([s["start"] for s in result["segments"]], [0, 8, 16])
            pieces = []
            for segment in result["segments"]:
                with wave.open(str(folder / segment["name"]), "rb") as clip:
                    self.assertEqual(clip.getframerate(), 32000)
                    self.assertEqual(clip.getnchannels(), 2)
                    pieces.append(clip.readframes(clip.getnframes()))
            with wave.open(str(folder / "master-32khz.wav"), "rb") as master:
                self.assertEqual(b"".join(pieces), master.readframes(master.getnframes()))
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), original_hash)
            with zipfile.ZipFile(folder / "prepared-audio.zip") as archive:
                self.assertEqual(len(archive.namelist()), 4)

    def test_rejects_unsupported_duration(self):
        with self.assertRaises(ValueError):
            prepare_audio(Path("absent"), Path("absent"), 7, "test")


if __name__ == "__main__":
    unittest.main()
