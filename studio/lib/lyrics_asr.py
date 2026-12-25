"""Extract lyrics / timed captions from an uploaded song.

Priority:
1. OpenAI Whisper API (if openai_api_key set)
2. Gemini multimodal audio (if gemini_api_key set)
3. Local openai-whisper / faster-whisper if installed (CPU, optional)

Returns plain text and optional SRT for the music UI.
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg yok — Pinokio PATH / conda")
    return exe


def prepare_vocal_wav(src: Path, *, max_sec: float = 600.0) -> Path:
    """Mono 16 kHz WAV clip for ASR (keeps original; writes temp file)."""
    if not src.exists():
        raise FileNotFoundError(f"şarkı yok: {src}")
    out = Path(tempfile.mkdtemp(prefix="h3_asr_")) / "clip.wav"
    # Cap length so API uploads stay reasonable; full track still OK up to max_sec
    cmd = [
        _ffmpeg(),
        "-y",
        "-i",
        str(src),
        "-t",
        f"{max(30.0, float(max_sec)):.1f}",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-vn",
        str(out),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not out.exists() or out.stat().st_size < 1000:
        shutil.rmtree(out.parent, ignore_errors=True)
        raise RuntimeError(f"ffmpeg wav hata: {(r.stderr or '')[-400:]}")
    return out


def _segments_to_srt(segments: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    n = 0
    for seg in segments:
        text = re.sub(r"\s+", " ", str(seg.get("text") or "")).strip()
        if not text:
            continue
        try:
            start = float(seg.get("start") or 0)
            end = float(seg.get("end") or (start + 2.0))
        except (TypeError, ValueError):
            continue
        if end <= start:
            end = start + 1.5
        n += 1

        def _fmt(t: float) -> str:
            ms = int(round(t * 1000))
            h, rem = divmod(ms, 3600_000)
            m, rem = divmod(rem, 60_000)
            s, milli = divmod(rem, 1000)
            return f"{h:02d}:{m:02d}:{s:02d},{milli:03d}"

        lines.append(f"{n}")
        lines.append(f"{_fmt(start)} --> {_fmt(end)}")
        lines.append(text)
        lines.append("")
    return "\n".join(lines).strip() + ("\n" if lines else "")


def _plain_from_srt(srt: str) -> str:
    out: list[str] = []
    for block in re.split(r"\n\s*\n", (srt or "").strip()):
        rows = [r.strip() for r in block.splitlines() if r.strip()]
        if len(rows) < 2:
            continue
        # drop index + timestamp
        body = rows[2:] if re.fullmatch(r"\d+", rows[0]) else rows[1:]
        if body and "-->" in body[0]:
            body = body[1:]
        text = " ".join(body).strip()
        if text:
            out.append(text)
    return "\n".join(out)


async def _openai_whisper(wav: Path, api_key: str) -> dict[str, Any]:
    import httpx

    data = wav.read_bytes()
    async with httpx.AsyncClient(timeout=600.0) as client:
        r = await client.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": ("track.wav", data, "audio/wav")},
            data={
                "model": "whisper-1",
                "response_format": "verbose_json",
                "timestamp_granularities[]": "segment",
            },
        )
    if r.status_code >= 400:
        raise RuntimeError(f"OpenAI Whisper {r.status_code}: {r.text[:400]}")
    payload = r.json()
    segments = []
    for s in payload.get("segments") or []:
        segments.append(
            {
                "start": s.get("start"),
                "end": s.get("end"),
                "text": s.get("text"),
            }
        )
    srt = _segments_to_srt(segments) if segments else ""
    plain = (payload.get("text") or "").strip() or _plain_from_srt(srt)
    return {
        "provider": "openai_whisper",
        "text": plain,
        "srt": srt or plain,
        "segments": segments,
    }


async def _gemini_audio_lyrics(wav: Path, api_key: str) -> dict[str, Any]:
    """Ask Gemini to transcribe vocals as timed SRT (works on singing reasonably)."""
    import base64

    import httpx

    b64 = base64.standard_b64encode(wav.read_bytes()).decode("ascii")
    # Prefer a current flash model; fall back names handled by retry below
    models = (
        "gemini-2.5-flash",
        "gemini-2.0-flash",
        "gemini-1.5-flash",
    )
    prompt = (
        "Transcribe the sung or spoken vocals in this audio track.\n"
        "Return ONLY a valid SRT subtitle file (no markdown fences, no commentary).\n"
        "Use the actual language of the lyrics. Keep wording faithful.\n"
        "If instrumental with no vocals, return an empty SRT (no cues).\n"
        "Timestamps must cover the vocal phrases you hear."
    )
    last_err = ""
    async with httpx.AsyncClient(timeout=600.0) as client:
        for model in models:
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={api_key}"
            )
            body = {
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {"text": prompt},
                            {
                                "inline_data": {
                                    "mime_type": "audio/wav",
                                    "data": b64,
                                }
                            },
                        ],
                    }
                ],
                "generationConfig": {"temperature": 0.1},
            }
            r = await client.post(url, json=body)
            if r.status_code >= 400:
                last_err = f"{model} {r.status_code}: {r.text[:300]}"
                continue
            data = r.json()
            parts = (
                (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts"))
                or []
            )
            text = ""
            for p in parts:
                text += str(p.get("text") or "")
            text = text.strip()
            text = re.sub(r"^```(?:srt|text)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text).strip()
            if not text:
                last_err = f"{model}: empty"
                continue
            plain = _plain_from_srt(text) if "-->" in text else text
            return {
                "provider": f"gemini:{model}",
                "text": plain,
                "srt": text if "-->" in text else "",
                "segments": [],
            }
    raise RuntimeError(f"Gemini lyric hata: {last_err or 'bilinmiyor'}")


def _local_whisper_sync(wav: Path) -> dict[str, Any]:
    # Prefer faster-whisper; fall back to openai-whisper
    try:
        from faster_whisper import WhisperModel

        model = WhisperModel("base", device="cpu", compute_type="int8")
        segments_iter, _info = model.transcribe(str(wav), vad_filter=True)
        segments = []
        plain_bits = []
        for s in segments_iter:
            t = (s.text or "").strip()
            if not t:
                continue
            segments.append({"start": s.start, "end": s.end, "text": t})
            plain_bits.append(t)
        srt = _segments_to_srt(segments)
        return {
            "provider": "faster_whisper_base_cpu",
            "text": "\n".join(plain_bits).strip(),
            "srt": srt,
            "segments": segments,
        }
    except ImportError:
        pass
    try:
        import whisper

        model = whisper.load_model("base")
        result = model.transcribe(str(wav), verbose=False)
        segments = []
        for s in result.get("segments") or []:
            segments.append(
                {"start": s.get("start"), "end": s.get("end"), "text": s.get("text")}
            )
        srt = _segments_to_srt(segments)
        return {
            "provider": "openai_whisper_local_base",
            "text": (result.get("text") or "").strip(),
            "srt": srt,
            "segments": segments,
        }
    except ImportError as e:
        raise RuntimeError(
            "Yerel Whisper yok. Ayarlar’dan OpenAI veya Gemini key ekle, "
            "veya studio venv’e: uv pip install faster-whisper"
        ) from e


async def transcribe_lyrics(
    audio_path: Path,
    *,
    openai_api_key: str = "",
    gemini_api_key: str = "",
    prefer: str = "auto",
    max_sec: float = 600.0,
) -> dict[str, Any]:
    """Transcribe vocals → {provider, text, srt, segments}."""
    wav = prepare_vocal_wav(audio_path, max_sec=max_sec)
    work = wav.parent
    try:
        oa = (openai_api_key or "").strip()
        gm = (gemini_api_key or "").strip()
        order: list[str] = []
        if prefer in ("openai", "gemini", "local"):
            order = [prefer]
        else:
            if oa:
                order.append("openai")
            if gm:
                order.append("gemini")
            order.append("local")

        errors: list[str] = []
        for kind in order:
            try:
                if kind == "openai":
                    if not oa:
                        raise RuntimeError("OpenAI key yok")
                    return await _openai_whisper(wav, oa)
                if kind == "gemini":
                    if not gm:
                        raise RuntimeError("Gemini key yok")
                    return await _gemini_audio_lyrics(wav, gm)
                if kind == "local":
                    return await asyncio.to_thread(_local_whisper_sync, wav)
            except Exception as e:
                errors.append(f"{kind}: {e}")
                continue
        raise RuntimeError(
            "Lyric çıkarılamadı — "
            + (" · ".join(errors) if errors else "sağlayıcı yok")
        )
    finally:
        shutil.rmtree(work, ignore_errors=True)
