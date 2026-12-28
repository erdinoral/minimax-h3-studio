"""Voice bridge executed by the AkiFactory interpreter.

Studio calls this for Edge TTS and RVC. It does not start the AkiFactory UI.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path


def edge_name(voice: str) -> str:
    text = (voice or "").strip()
    for suffix in ("-Female", "-Male"):
        if text.endswith(suffix):
            return text[: -len(suffix)]
    return text


async def speak(text: str, voice: str, rate: float, out: Path) -> None:
    import edge_tts

    pct = int(round((float(rate or 1.0) - 1.0) * 100))
    rate_text = f"{pct:+d}%"
    communicate = edge_tts.Communicate(text.strip(), edge_name(voice), rate=rate_text)
    out.parent.mkdir(parents=True, exist_ok=True)
    await communicate.save(str(out))
    if not out.is_file() or out.stat().st_size < 64:
        raise RuntimeError("Edge TTS produced no audio")


def catalog(root: Path) -> dict:
    sys.path.insert(0, str(root / "src"))
    from akifactory import languages
    from akifactory.rvc_registry import discover_voices
    from akifactory.rvc_tts import is_rvc_available, rvc_package_installed

    edge = {}
    for lang, voices in languages.EDGE_VOICES.items():
        edge[lang] = [{"id": item["id"], "label": item["label"]} for item in voices]
    rvc = []
    for voice in discover_voices():
        rvc.append({
            "id": voice.id,
            "label": voice.label,
            "lang": voice.lang,
            "gender": voice.gender,
            "pitch": voice.pitch,
            "index_rate": voice.index_rate,
            "edge_voice": voice.edge_voice,
        })
    return {
        "edge": edge,
        "rvc": rvc,
        "edge_ready": True,
        "rvc_ready": bool(is_rvc_available()),
        "rvc_package": bool(rvc_package_installed()),
        "languages": languages.list_for_ui(),
    }


def convert(root: Path, src: Path, voice: str, pitch: int | None, index_rate: float | None, out: Path) -> None:
    sys.path.insert(0, str(root / "src"))
    from akifactory.rvc_tts import convert_audio_file_sync

    kwargs = {}
    if pitch is not None:
        kwargs["pitch"] = pitch
    if index_rate is not None:
        kwargs["index_rate"] = index_rate
    convert_audio_file_sync(str(src), str(out), voice_id=voice, **kwargs)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("catalog", "speak", "convert"))
    parser.add_argument("--root", required=True)
    parser.add_argument("--text", default="")
    parser.add_argument("--voice", default="")
    parser.add_argument("--rate", type=float, default=1.0)
    parser.add_argument("--pitch", type=int, default=None)
    parser.add_argument("--index-rate", type=float, default=None)
    parser.add_argument("--input", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    root = Path(args.root)
    if args.command == "catalog":
        json.dump(catalog(root), sys.stdout, ensure_ascii=False)
        return 0
    if args.command == "speak":
        if not args.text.strip() or not args.voice or not args.out:
            raise SystemExit("speak needs --text, --voice and --out")
        asyncio.run(speak(args.text, args.voice, args.rate, Path(args.out)))
        return 0
    if not args.input or not args.voice or not args.out:
        raise SystemExit("convert needs --input, --voice and --out")
    convert(root, Path(args.input), args.voice, args.pitch, args.index_rate, Path(args.out))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(str(exc)[:500])
        raise SystemExit(1)
