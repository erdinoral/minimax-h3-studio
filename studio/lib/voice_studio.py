"""Audio Sync voice hub: narrators, saved clips, and voice conversion."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

STUDIO = Path(__file__).resolve().parents[1]
BRIDGE = STUDIO / "tools" / "aki_voice_bridge.py"

FALLBACK_EDGE = {
    "tr": [
        {"id": "tr-TR-AhmetNeural-Male", "label": "Erkek — Ahmet"},
        {"id": "tr-TR-EmelNeural-Female", "label": "Kadın — Emel"},
    ],
    "en": [
        {"id": "en-US-JennyNeural-Female", "label": "Jenny"},
        {"id": "en-US-GuyNeural-Male", "label": "Guy"},
    ],
    "de": [
        {"id": "de-DE-ConradNeural-Male", "label": "Conrad"},
        {"id": "de-DE-KatjaNeural-Female", "label": "Katja"},
    ],
    "fr": [
        {"id": "fr-FR-HenriNeural-Male", "label": "Henri"},
        {"id": "fr-FR-DeniseNeural-Female", "label": "Denise"},
    ],
    "es": [
        {"id": "es-ES-AlvaroNeural-Male", "label": "Álvaro"},
        {"id": "es-ES-ElviraNeural-Female", "label": "Elvira"},
    ],
    "pl": [
        {"id": "pl-PL-MarekNeural-Male", "label": "Marek"},
        {"id": "pl-PL-ZofiaNeural-Female", "label": "Zofia"},
    ],
}

LANGUAGES = [
    {"id": "tr", "label": "Türkçe"},
    {"id": "en", "label": "English"},
    {"id": "de", "label": "Deutsch"},
    {"id": "fr", "label": "Français"},
    {"id": "es", "label": "Español"},
    {"id": "pl", "label": "Polski"},
]

AUDIO_EXT = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac"}
VIDEO_EXT = {".mp4", ".webm", ".mov", ".mkv"}
CLIP_ID = re.compile(r"^[a-f0-9]{12}$")


def library_dir(data: Path) -> Path:
    path = data / "voice_library"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read_json(path: Path, fallback):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback
    return data if isinstance(data, type(fallback)) else fallback


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def find_akifactory() -> Path | None:
    env = (os.environ.get("H3_AKIFACTORY_ROOT") or "").strip()
    candidates = [Path(env)] if env else [Path.home() / "Desktop" / "AkiFactory"]
    for root in candidates:
        python = root / ".venv" / "Scripts" / "python.exe"
        if not python.is_file():
            python = root / ".venv" / "bin" / "python"
        if root.is_dir() and python.is_file() and (root / "src" / "akifactory").is_dir():
            return root
    return None


def aki_python(root: Path) -> Path:
    win = root / ".venv" / "Scripts" / "python.exe"
    return win if win.is_file() else root / ".venv" / "bin" / "python"


def run_bridge(root: Path, args: list[str], timeout: int = 180) -> str:
    cmd = [str(aki_python(root)), str(BRIDGE), *args, "--root", str(root)]
    result = subprocess.run(
        cmd, cwd=str(root), capture_output=True, text=True, timeout=timeout,
        encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "Voice bridge failed").strip()
        raise RuntimeError(detail[:400])
    return result.stdout


def catalog() -> dict:
    edge = {lang: list(voices) for lang, voices in FALLBACK_EDGE.items()}
    payload = {
        "languages": LANGUAGES,
        "edge": edge,
        "rvc": [],
        "engines": {
            "edge": {"id": "edge", "ready": False, "label": "Edge TTS"},
            "rvc": {"id": "rvc", "ready": False, "label": "RVC"},
        },
        "source": "builtin",
    }
    root = find_akifactory()
    if not root:
        return payload
    try:
        remote = json.loads(run_bridge(root, ["catalog"], timeout=40) or "{}")
    except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
        payload["source"] = "akifactory-unavailable"
        return payload
    for lang, voices in (remote.get("edge") or {}).items():
        if isinstance(voices, list) and voices:
            edge[str(lang)] = voices
    payload["edge"] = edge
    payload["rvc"] = remote.get("rvc") if isinstance(remote.get("rvc"), list) else []
    payload["engines"]["edge"]["ready"] = bool(remote.get("edge_ready"))
    payload["engines"]["rvc"]["ready"] = bool(remote.get("rvc_ready"))
    payload["source"] = "akifactory"
    return payload


def list_clips(data: Path) -> list[dict]:
    rows = _read_json(library_dir(data) / "clips.json", [])
    return [row for row in rows if isinstance(row, dict) and CLIP_ID.fullmatch(str(row.get("id") or ""))]


def list_presets(data: Path) -> list[dict]:
    rows = _read_json(library_dir(data) / "presets.json", [])
    return [row for row in rows if isinstance(row, dict) and row.get("id")]


def save_preset(data: Path, body: dict) -> dict:
    name = str(body.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("Give the voice preset a name.")
    language = str(body.get("language") or "tr").strip().lower()[:8]
    engine = str(body.get("engine") or "edge").strip().lower()
    if engine not in ("edge", "rvc", "recording"):
        raise ValueError("Choose Edge TTS, RVC, or a recording.")
    preset = {
        "id": uuid.uuid4().hex[:12],
        "name": name,
        "language": language,
        "engine": engine,
        "voice": str(body.get("voice") or "")[:80],
        "rvc_voice": str(body.get("rvc_voice") or "")[:80],
        "pitch": int(body.get("pitch") or 0),
        "rate": float(body.get("rate") or 1),
    }
    rows = list_presets(data)
    rows.insert(0, preset)
    _write_json(library_dir(data) / "presets.json", rows[:40])
    return preset


def delete_preset(data: Path, preset_id: str) -> None:
    rows = [row for row in list_presets(data) if row.get("id") != preset_id]
    _write_json(library_dir(data) / "presets.json", rows)


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg is unavailable")
    return exe


def to_wav(src: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [_ffmpeg(), "-y", "-i", str(src), "-ac", "1", "-ar", "32000", str(dest)],
        capture_output=True, text=True,
    )
    if result.returncode != 0 or not dest.is_file():
        raise RuntimeError((result.stderr or "Could not convert audio")[:300])
    return dest


def extract_audio(src: Path, dest: Path) -> Path:
    return to_wav(src, dest)


def mux_video(video: Path, audio: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [_ffmpeg(), "-y", "-i", str(video), "-i", str(audio),
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-shortest", str(dest)],
        capture_output=True, text=True,
    )
    if result.returncode != 0 or not dest.is_file():
        raise RuntimeError((result.stderr or "Could not put the new voice on the video")[:300])
    return dest


def remember_clip(data: Path, wav: Path, meta: dict) -> dict:
    clip_id = uuid.uuid4().hex[:12]
    folder = library_dir(data)
    stored = folder / f"{clip_id}.wav"
    shutil.copy2(wav, stored)
    row = {
        "id": clip_id,
        "name": str(meta.get("name") or stored.name)[:120],
        "language": str(meta.get("language") or "")[:8],
        "engine": str(meta.get("engine") or "recording")[:20],
        "voice": str(meta.get("voice") or "")[:80],
        "kind": str(meta.get("kind") or "audio")[:12],
        "url": f"/api/voice/library/{clip_id}/audio",
        "video_url": None,
    }
    video = meta.get("video")
    if video:
        video_path = folder / f"{clip_id}.mp4"
        shutil.copy2(video, video_path)
        row["video_url"] = f"/api/voice/library/{clip_id}/video"
        row["kind"] = "video"
    rows = list_clips(data)
    rows.insert(0, row)
    _write_json(folder / "clips.json", rows[:80])
    return row


def clip_file(data: Path, clip_id: str, kind: str = "audio") -> Path:
    if not CLIP_ID.fullmatch(clip_id or ""):
        raise ValueError("Unknown voice clip")
    path = library_dir(data) / (f"{clip_id}.mp4" if kind == "video" else f"{clip_id}.wav")
    if not path.is_file():
        raise ValueError("Voice clip is missing")
    return path


def delete_clip(data: Path, clip_id: str) -> None:
    if not CLIP_ID.fullmatch(clip_id or ""):
        raise ValueError("Unknown voice clip")
    folder = library_dir(data)
    for suffix in (".wav", ".mp4"):
        path = folder / f"{clip_id}{suffix}"
        if path.is_file():
            path.unlink()
    _write_json(folder / "clips.json", [row for row in list_clips(data) if row.get("id") != clip_id])


def speak_to_wav(text: str, voice: str, rate: float, engine: str, rvc_voice: str, pitch: int, work: Path) -> Path:
    root = find_akifactory()
    if not root:
        raise RuntimeError("AkiFactory voice runtime was not found.")
    spoken = work / "spoken.mp3"
    run_bridge(root, ["speak", "--text", text, "--voice", voice, "--rate", str(rate), "--out", str(spoken)], timeout=120)
    wav = work / "spoken.wav"
    to_wav(spoken, wav)
    if engine != "rvc":
        return wav
    if not rvc_voice:
        raise ValueError("Choose an RVC voice.")
    converted = work / "converted.wav"
    args = ["convert", "--input", str(wav), "--voice", rvc_voice, "--out", str(converted), "--pitch", str(int(pitch))]
    run_bridge(root, args, timeout=300)
    final = work / "voice.wav"
    to_wav(converted, final)
    return final


def convert_to_wav(src: Path, rvc_voice: str, pitch: int, work: Path) -> Path:
    root = find_akifactory()
    if not root:
        raise RuntimeError("AkiFactory voice runtime was not found.")
    prepared = work / "source.wav"
    to_wav(src, prepared)
    converted = work / "converted.wav"
    run_bridge(
        root,
        ["convert", "--input", str(prepared), "--voice", rvc_voice, "--out", str(converted), "--pitch", str(int(pitch))],
        timeout=300,
    )
    final = work / "voice.wav"
    to_wav(converted, final)
    return final
