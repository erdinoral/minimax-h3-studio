"""Convert once, then split PCM audio at exact sample boundaries."""
from pathlib import Path
import json
import subprocess
import wave
import zipfile
from .music import _ffmpeg

LENGTHS = (5, 6, 8, 10, 15)


def prepare_audio(source: Path, folder: Path, seconds: int, label: str) -> dict:
    if seconds not in LENGTHS:
        raise ValueError("Choose 5, 6, 8, 10 or 15 seconds.")
    master = folder / "master-32khz.wav"
    result = subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin",
        "-y", "-i", str(source), "-map", "0:a:0", "-vn", "-ar", "32000", "-ac", "2",
        "-c:a", "pcm_s16le", str(master)], capture_output=True, timeout=300)
    if result.returncode:
        raise ValueError("Could not decode this recording. Try WAV, MP3, FLAC, M4A or OGG.")
    segments = []
    with wave.open(str(master), "rb") as incoming:
        rate, total = incoming.getframerate(), incoming.getnframes()
        if not total:
            raise ValueError("The recording contains no audio.")
        if total / rate > 3600:
            raise ValueError("Please use a recording under one hour.")
        chunk = seconds * rate
        for index, offset in enumerate(range(0, total, chunk), 1):
            name = f"clip-{index:03d}.wav"
            count = min(chunk, total - offset)
            with wave.open(str(folder / name), "wb") as output:
                output.setparams(incoming.getparams())
                output.writeframes(incoming.readframes(count))
            segments.append({"name": name, "index": index, "start": offset / rate,
                             "end": (offset + count) / rate, "duration": count / rate})
    manifest = {"source": label, "sample_rate": 32000, "channels": 2,
                "segment_seconds": seconds, "duration": total / rate, "segments": segments}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    with zipfile.ZipFile(folder / "prepared-audio.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(folder / "manifest.json", "manifest.json")
        for segment in segments:
            archive.write(folder / segment["name"], segment["name"])
    return manifest
