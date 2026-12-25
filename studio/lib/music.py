"""Song upload, duration probe, and final mux helpers for H3 Studio."""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Optional


ALLOWED_EXT = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma"}


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg bulunamadı (Pinokio PATH / conda)")
    return exe


def _ffprobe() -> str:
    exe = shutil.which("ffprobe")
    if not exe:
        raise RuntimeError("ffprobe bulunamadı (Pinokio PATH / conda)")
    return exe


def probe_duration_sec(path: Path) -> float:
    cmd = [
        _ffprobe(),
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe hata: {(r.stderr or '')[-400:]}")
    try:
        return max(0.1, float((r.stdout or "").strip()))
    except ValueError as e:
        raise RuntimeError(f"süre okunamadı: {r.stdout!r}") from e


def suggested_sections(duration_sec: float, clip_sec: int = 5) -> list[dict[str, Any]]:
    """Coarse song sections for director timing (not DSP beat-tracking)."""
    d = float(duration_sec)
    if d <= 0:
        return []
    # Typical pop/phonk-ish layout scaled to length
    raw = [
        ("intro", 0.0, min(15.0, d * 0.12)),
        ("verse", min(15.0, d * 0.12), min(d * 0.45, d * 0.12 + 40)),
        ("chorus", min(d * 0.45, d * 0.12 + 40), min(d * 0.70, d * 0.45 + 35)),
        ("bridge", min(d * 0.70, d * 0.45 + 35), min(d * 0.85, d)),
        ("outro", min(d * 0.85, d), d),
    ]
    out: list[dict[str, Any]] = []
    for name, a, b in raw:
        a = max(0.0, min(a, d))
        b = max(a, min(b, d))
        if b - a < 0.5:
            continue
        shots = max(1, math.ceil((b - a) / clip_sec))
        out.append(
            {
                "name": name,
                "startSec": round(a, 2),
                "endSec": round(b, 2),
                "approxShots": shots,
            }
        )
    return out


def _section_at(sections: list[dict[str, Any]], t_mid: float) -> str:
    for s in sections:
        if float(s.get("startSec") or 0) <= t_mid < float(s.get("endSec") or 0) + 0.001:
            return str(s.get("name") or "verse")
    return sections[-1].get("name") if sections else "verse"


def _mean_volume_db(path: Path, start: float, length: float) -> Optional[float]:
    cmd = [
        _ffmpeg(),
        "-hide_banner",
        "-nostats",
        "-ss",
        f"{max(0.0, start):.2f}",
        "-t",
        f"{max(0.2, length):.2f}",
        "-i",
        str(path),
        "-af",
        "volumedetect",
        "-f",
        "null",
        "-",
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    m = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", r.stderr or "", re.I)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def probe_energy_timeline(
    path: Path,
    *,
    duration_sec: float,
    clip_sec: int = 5,
) -> list[dict[str, Any]]:
    """Loudness per clip window (ffmpeg volumedetect). Not beat-tracking."""
    clip = int(clip_sec) if int(clip_sec or 0) in (4, 5, 6, 8, 10, 15) else 5
    dur = max(0.1, float(duration_sec))
    n = max(1, math.ceil(dur / clip))
    window = clip
    if n > 36:
        window = max(clip, int(math.ceil(dur / 36)))
        n = max(1, math.ceil(dur / window))
    sections = suggested_sections(dur, clip)
    levels: list[Optional[float]] = []
    for i in range(n):
        a = i * window
        length = min(window, max(0.2, dur - a))
        levels.append(_mean_volume_db(path, a, length))
    valid = [x for x in levels if x is not None]
    if not valid:
        return []
    ranked = sorted(valid)
    lo_cut = ranked[max(0, int(len(ranked) * 0.35))]
    hi_cut = ranked[min(len(ranked) - 1, int(len(ranked) * 0.72))]
    out: list[dict[str, Any]] = []
    for i, db in enumerate(levels):
        a = round(i * window, 2)
        b = round(min(dur, (i + 1) * window), 2)
        if db is None:
            energy = "mid"
        elif db <= lo_cut:
            energy = "low"
        elif db >= hi_cut:
            energy = "high"
        else:
            energy = "mid"
        mid = (a + b) / 2.0
        out.append(
            {
                "index": i + 1,
                "startSec": a,
                "endSec": b,
                "meanDb": round(db, 1) if db is not None else None,
                "energy": energy,
                "section": _section_at(sections, mid),
            }
        )
    return out


def stamp_shots_with_timeline(brief: dict[str, Any], timeline: list[dict[str, Any]]) -> dict[str, Any]:
    shots = brief.get("shots") if isinstance(brief.get("shots"), list) else []
    for i, shot in enumerate(shots):
        if not isinstance(shot, dict) or i >= len(timeline):
            continue
        t = timeline[i]
        shot["startSec"] = t.get("startSec")
        shot["endSec"] = t.get("endSec")
        shot["energy"] = t.get("energy")
        shot["section"] = t.get("section")
        act = (shot.get("action") or "").strip()
        tag = f"{t.get('section')} · {t.get('energy')} energy"
        if tag.lower() not in act.lower():
            shot["action"] = f"{tag}; {act}" if act else tag
    brief["shots"] = shots
    brief["force_continue"] = True
    brief["silentAudio"] = True
    return brief


def save_upload(
    music_dir: Path,
    *,
    filename: str,
    data: bytes,
) -> dict[str, Any]:
    music_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(filename or "track.mp3").suffix.lower() or ".mp3"
    if ext not in ALLOWED_EXT:
        raise ValueError(f"desteklenmeyen format: {ext}")
    mid = str(uuid.uuid4())
    dest = music_dir / f"{mid}{ext}"
    dest.write_bytes(data)
    duration = probe_duration_sec(dest)
    meta = {
        "id": mid,
        "filename": Path(filename).name,
        "path": str(dest),
        "ext": ext,
        "durationSec": round(duration, 3),
        "created_at": time.time(),
        "lyrics": "",
        "concept": "",
    }
    (music_dir / f"{mid}.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return meta


def load_meta(music_dir: Path, music_id: str) -> dict[str, Any]:
    p = music_dir / f"{music_id}.json"
    if not p.exists():
        raise FileNotFoundError("şarkı kaydı yok")
    meta = json.loads(p.read_text(encoding="utf-8"))
    path = Path(meta.get("path") or "")
    if not path.exists():
        # recover by glob
        hits = list(music_dir.glob(f"{music_id}.*"))
        hits = [h for h in hits if h.suffix.lower() in ALLOWED_EXT]
        if not hits:
            raise FileNotFoundError("şarkı dosyası yok")
        meta["path"] = str(hits[0])
    return meta


def update_meta(music_dir: Path, music_id: str, **fields: Any) -> dict[str, Any]:
    meta = load_meta(music_dir, music_id)
    meta.update({k: v for k, v in fields.items() if v is not None})
    (music_dir / f"{music_id}.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return meta


def parse_lyric_cues(text: str) -> list[dict[str, Any]]:
    """Parse timed lyrics from SRT, WebVTT, LRC, or plain lines.

    Returns cues: [{startSec, endSec|None, text}, ...] sorted by start.
    Plain lines (no timestamps) get startSec=None — caller distributes evenly.
    """
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        return []

    def _ts_to_sec(h: str, m: str, s: str, ms: str = "0") -> float:
        frac = ms.ljust(3, "0")[:3]
        return int(h) * 3600 + int(m) * 60 + int(s) + int(frac) / 1000.0

    cues: list[dict[str, Any]] = []

    # SRT blocks
    srt_blocks = re.findall(
        r"(?ms)^\s*\d+\s*\n"
        r"(\d{2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*"
        r"(\d{2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*\n"
        r"(.+?)(?=\n\s*\n|\n\s*\d+\s*\n|\Z)",
        raw,
    )
    if srt_blocks:
        for h1, m1, s1, ms1, h2, m2, s2, ms2, body in srt_blocks:
            line = re.sub(r"<[^>]+>", "", body)
            line = re.sub(r"\s+", " ", line).strip()
            if not line:
                continue
            cues.append(
                {
                    "startSec": round(_ts_to_sec(h1, m1, s1, ms1), 3),
                    "endSec": round(_ts_to_sec(h2, m2, s2, ms2), 3),
                    "text": line,
                }
            )
        return sorted(cues, key=lambda c: float(c["startSec"]))

    # WebVTT (skip header)
    if "WEBVTT" in raw[:80].upper() or "-->" in raw:
        vtt = re.findall(
            r"(?ms)^(?:\s*\d+\s*\n)?"
            r"(?:(\d{2}):)?(\d{2}):(\d{2})[.,](\d{1,3})\s*-->\s*"
            r"(?:(\d{2}):)?(\d{2}):(\d{2})[.,](\d{1,3})\s*\n"
            r"(.+?)(?=\n\s*\n|\Z)",
            raw,
        )
        if vtt:
            for h1, m1, s1, ms1, h2, m2, s2, ms2, body in vtt:
                line = re.sub(r"<[^>]+>", "", body)
                line = re.sub(r"\s+", " ", line).strip()
                if not line or line.upper().startswith("WEBVTT"):
                    continue
                cues.append(
                    {
                        "startSec": round(_ts_to_sec(h1 or "0", m1, s1, ms1), 3),
                        "endSec": round(_ts_to_sec(h2 or "0", m2, s2, ms2), 3),
                        "text": line,
                    }
                )
            if cues:
                return sorted(cues, key=lambda c: float(c["startSec"]))

    # LRC [mm:ss.xx] or [mm:ss]
    lrc = re.findall(
        r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]\s*(.+)",
        raw,
    )
    if lrc:
        for m, s, ms, body in lrc:
            line = body.strip()
            if not line:
                continue
            start = int(m) * 60 + int(s) + (int((ms or "0").ljust(3, "0")[:3]) / 1000.0)
            cues.append({"startSec": round(start, 3), "endSec": None, "text": line})
        cues.sort(key=lambda c: float(c["startSec"]))
        for i, c in enumerate(cues):
            if c["endSec"] is None:
                if i + 1 < len(cues):
                    c["endSec"] = cues[i + 1]["startSec"]
                else:
                    c["endSec"] = float(c["startSec"]) + 4.0
        return cues

    # Plain lines — no timestamps
    for line in raw.split("\n"):
        t = line.strip()
        if not t or t.startswith("#"):
            continue
        # skip SRT index-only lines
        if re.fullmatch(r"\d+", t):
            continue
        cues.append({"startSec": None, "endSec": None, "text": t})
    return cues


def map_lyrics_to_windows(
    cues: list[dict[str, Any]],
    windows: list[dict[str, Any]],
    *,
    duration_sec: float = 0.0,
) -> list[dict[str, Any]]:
    """Attach lyric lines that overlap each shot window (energy timeline row)."""
    if not windows:
        return []
    timed = [c for c in cues if c.get("startSec") is not None]
    plain = [c for c in cues if c.get("startSec") is None]
    out: list[dict[str, Any]] = []

    if timed:
        for w in windows:
            a = float(w.get("startSec") or 0)
            b = float(w.get("endSec") or a)
            lines: list[str] = []
            for c in timed:
                cs = float(c["startSec"])
                ce = float(c["endSec"] if c.get("endSec") is not None else cs + 3.0)
                if ce < a or cs > b:
                    continue
                t = str(c.get("text") or "").strip()
                if t and t not in lines:
                    lines.append(t)
            row = dict(w)
            row["lyrics"] = lines
            row["lyricText"] = " / ".join(lines)[:400]
            out.append(row)
        return out

    # Distribute plain lines across windows
    n = len(windows)
    for i, w in enumerate(windows):
        lines: list[str] = []
        if plain:
            # map line i*len/n .. 
            start_i = int(i * len(plain) / n)
            end_i = int((i + 1) * len(plain) / n)
            if end_i <= start_i:
                end_i = min(len(plain), start_i + 1)
            for c in plain[start_i:end_i]:
                t = str(c.get("text") or "").strip()
                if t:
                    lines.append(t)
        row = dict(w)
        row["lyrics"] = lines
        row["lyricText"] = " / ".join(lines)[:400]
        out.append(row)
    return out


def build_song_director_seed(
    *,
    meta: dict[str, Any],
    clip_sec: int,
    lyrics: str = "",
    concept: str = "",
    visual_style: str = "realistic",
    timeline: Optional[list[dict[str, Any]]] = None,
    typography: bool = False,
    local_tier: Optional[str] = None,
) -> str:
    from lib.embedded_llm import (
        local_music_analyst_addendum,
        min_chars_for_tier,
        normalize_local_tier,
    )

    dur = float(meta.get("durationSec") or 0)
    n = max(1, math.ceil(dur / clip_sec))
    sections = suggested_sections(dur, clip_sec)
    lyr = (lyrics or meta.get("lyrics") or "").strip()
    idea = (concept or meta.get("concept") or "").strip()
    sec_txt = json.dumps(sections, ensure_ascii=False)
    tl = list(timeline or meta.get("energyTimeline") or [])
    cues = parse_lyric_cues(lyr)
    mapped = map_lyrics_to_windows(cues, tl[:n] if tl else [], duration_sec=dur)
    if not mapped and tl:
        mapped = map_lyrics_to_windows(cues, tl[:n], duration_sec=dur)

    if mapped:
        rows = []
        for t in mapped:
            db = t.get("meanDb")
            db_s = f"{db}dB" if db is not None else "?"
            lyr_s = t.get("lyricText") or "(bu pencerede söz yok)"
            rows.append(
                f"#{t.get('index')} {t.get('startSec')}–{t.get('endSec')}s "
                f"{t.get('section')} energy={t.get('energy')} rms={db_s}\n"
                f"   LYRICS: {lyr_s}"
            )
        tl_txt = "\n".join(rows)
    elif tl:
        rows = []
        for t in tl[:n]:
            db = t.get("meanDb")
            db_s = f"{db}dB" if db is not None else "?"
            rows.append(
                f"#{t.get('index')} {t.get('startSec')}–{t.get('endSec')}s "
                f"{t.get('section')} energy={t.get('energy')} rms={db_s}"
            )
        tl_txt = "\n".join(rows)
    else:
        tl_txt = "(enerji ölçümü yok — bölüm tahminine uy)"

    timed_n = sum(1 for c in cues if c.get("startSec") is not None)
    plain_n = sum(1 for c in cues if c.get("startSec") is None)
    if cues:
        lyr_meta = (
            f"{len(cues)} satır"
            + (f" · {timed_n} zamanlı (SRT/LRC/VTT)" if timed_n else "")
            + (f" · {plain_n} düz satır" if plain_n else "")
        )
    else:
        lyr_meta = "söz yok"

    if typography and cues:
        text_rules = (
            "TİPOGRAFİ MV (zorunlu):\n"
            "- Her shot’ta LYRICS satırındaki sözler EKRANDA görünsün "
            "(designed spatial typography / kinetic type — sıradan YouTube altyazısı gibi değil).\n"
            "- Typography metni LYRICS ile kelime kelime aynı olsun; uydurma / çevirme yok.\n"
            "- Ağız şarkı söylemesin (lip-sync yok — şarkı sonra mux). Performans jesti / kamera / ışık.\n"
            "- energy=high → daha büyük tipografi + hızlı kesim hissi; energy=low → sade tek satır.\n"
            "- h3Prompt içinde açıkça: On-screen text reading \"…\" with the exact lyric for this window.\n"
        )
    else:
        text_rules = (
            "- Söz varsa o zaman aralığındaki duyguyu yansıt; ekranda yazı/lyric overlay YOK "
            "(altyazı burn-in yok) — sadece görüntü hikâyesi.\n"
            "- Ağız şarkı söylemesin, lip-sync yok.\n"
        )

    # Cap lyric dump for small local context windows
    lyr_cap = 8000
    if local_tier:
        t = normalize_local_tier(local_tier)
        lyr_cap = 2500 if t == "light" else 4500 if t == "mid" else 7000
    lyr_block = lyr[:lyr_cap] if lyr else "(söz yok — enerji eğrisine göre sahne yaz; uydurma lyric overlay yazma)"
    min_c = min_chars_for_tier(local_tier) if local_tier else 1100
    local_note = local_music_analyst_addendum(local_tier) if local_tier else ""

    local_plan = ""
    if local_tier:
        local_plan = (
            f"\nYEREL MODEL · ŞARKI ANALİSTİ ({normalize_local_tier(local_tier)}):\n"
            f"- Rolün: Music Video Analyst (yönetmen sohbeti değil).\n"
            "- `reply` içinde 'yönetmen olarak' / 'as the director' YAZMA.\n"
            f"- Önce characters[] + shotOutline[{n}] (title, beat, camera, energy) yaz.\n"
            f"- Mümkünse shots[] da doldur; her h3Prompt ≥{min_c} karakter İngilizce SCENE.\n"
            "- JSON dışında sohbet yazma. ready:true zorunlu.\n"
            "- `reply` içinde kendini Analist olarak tanıt (kısa).\n"
        )

    return (
        f"ROL: Şarkı / müzik klibi ANALİSTİ. Bu turda Yönetmen değilsin — şarkıyı analiz edip brief yaz.\n"
        f"Müzik klibi üret. Şarkı: {meta.get('filename')} · süre {dur:.1f}sn · "
        f"klip {clip_sec}sn → tam {n} shot, TEK continue zinciri (shot1 standalone, 2+ continue).\n"
        f"purpose=music_video visualStyle={visual_style} aspect=16:9 "
        f"totalDurationSec={int(round(dur))} expectedShotCount={n} clipDurationSec={clip_sec} "
        f"silentAudio=true force_continue=true typography={'true' if typography else 'false'}.\n"
        f"Konsept: {idea or 'cinematic music video; one lead, one wardrobe, one primary location'}\n"
        f"Altyazı/söz analizi: {lyr_meta}\n"
        f"Bölüm tahmini: {sec_txt}\n"
        f"SHOT ZAMAN ÇİZELGESİ (her satır = bir shot; LYRICS = o penceredeki söz):\n"
        f"{tl_txt}\n"
        f"Ham söz / SRT kaynağı:\n{lyr_block}\n\n"
        "TUTARLILIK (zorunlu):\n"
        "- characters[] içinde 1–2 kişi: age, face, hair, eyes, build, EXACT wardrobe. "
        "Her h3Prompt aynı kartı tekrarlar; kıyafet/saç değişmez.\n"
        "- Tek ana mekân (veya tek gece/tek iç mekân). Chorus’ta kamera/ışık büyür, set değişmez.\n"
        "- Shot 2+ h3Prompt 'Continue directly from the previous shot.' + Same [names], identical clothing.\n"
        f"- Her shot ≥{min_c} karakter İngilizce SCENE; energy=high ise daha geniş hareket / ışık; "
        "energy=low ise yakın, yavaş, mikro eylem.\n"
        f"{text_rules}"
        "CRITICAL silentAudio=true: no dialogue, no singing, no SFX, no generated music — "
        "SILENT VISUAL ONLY (song muxed later).\n"
        f"{local_plan}"
        "Bitince ready:true ile TAM JSON brief ver (purpose=music_video, silentAudio=true, characters[], shots[n])."
        f"{local_note}"
    )


def concat_and_mux(
    *,
    video_paths: list[Path],
    audio_path: Path,
    out_path: Path,
) -> Path:
    """Concat clips (video only), then replace audio with the user song."""
    if not video_paths:
        raise ValueError("birleştirilecek video yok")
    for p in video_paths:
        if not p.exists():
            raise FileNotFoundError(f"video yok: {p}")
    if not audio_path.exists():
        raise FileNotFoundError(f"şarkı yok: {audio_path}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    work = out_path.parent / f"_mux_{out_path.stem}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        list_file = work / "concat.txt"
        lines = []
        for p in video_paths:
            # ffmpeg concat demuxer needs escaped single quotes
            esc = str(p.resolve()).replace("'", r"'\''")
            lines.append(f"file '{esc}'")
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        silent = work / "concat_silent.mp4"
        cmd1 = [
            _ffmpeg(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            str(silent),
        ]
        r1 = subprocess.run(cmd1, capture_output=True, text=True)
        if r1.returncode != 0 or not silent.exists():
            # re-encode fallback (codec mismatch across clips)
            cmd1b = [
                _ffmpeg(),
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-an",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-r",
                "24",
                str(silent),
            ]
            r1b = subprocess.run(cmd1b, capture_output=True, text=True)
            if r1b.returncode != 0 or not silent.exists():
                raise RuntimeError(
                    f"video birleştirme başarısız: {(r1b.stderr or r1.stderr or '')[-600:]}"
                )

        cmd2 = [
            _ffmpeg(),
            "-y",
            "-i",
            str(silent),
            "-i",
            str(audio_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            str(out_path),
        ]
        r2 = subprocess.run(cmd2, capture_output=True, text=True)
        if r2.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"şarkı mux başarısız: {(r2.stderr or '')[-600:]}")
        return out_path
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _has_audio_stream(path: Path) -> bool:
    cmd = [
        _ffprobe(),
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_type",
        "-of",
        "csv=p=0",
        str(path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return bool((r.stdout or "").strip())


def _normalize_clip_keep_audio(src: Path, dest: Path) -> None:
    """H264 + stereo AAC so concat/amix stay compatible. Silent clips get room tone."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if _has_audio_stream(src):
        cmd = [
            _ffmpeg(),
            "-y",
            "-i",
            str(src),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "24",
            "-c:a",
            "aac",
            "-ar",
            "32000",
            "-ac",
            "2",
            "-b:a",
            "160k",
            str(dest),
        ]
    else:
        cmd = [
            _ffmpeg(),
            "-y",
            "-i",
            str(src),
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=32000:cl=stereo",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-r",
            "24",
            "-c:a",
            "aac",
            "-shortest",
            str(dest),
        ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not dest.exists():
        raise RuntimeError(f"klip normalize başarısız: {(r.stderr or '')[-600:]}")


def concat_keep_audio(*, video_paths: list[Path], out_path: Path) -> Path:
    """Join clips in order, keep each clip's dialogue/SFX."""
    if not video_paths:
        raise ValueError("birleştirilecek video yok")
    for p in video_paths:
        if not p.exists():
            raise FileNotFoundError(f"video yok: {p}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    work = out_path.parent / f"_cinema_cat_{out_path.stem}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        normalized: list[Path] = []
        for i, p in enumerate(video_paths):
            dest = work / f"clip_{i:03d}.mp4"
            _normalize_clip_keep_audio(p, dest)
            normalized.append(dest)
        list_file = work / "concat.txt"
        lines = []
        for p in normalized:
            esc = str(p.resolve()).replace("'", r"'\''")
            lines.append(f"file '{esc}'")
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        cmd = [
            _ffmpeg(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            str(out_path),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"video birleştirme başarısız: {(r.stderr or '')[-600:]}")
        return out_path
    finally:
        shutil.rmtree(work, ignore_errors=True)


def concat_keep_audio_mix_score(
    *,
    video_paths: list[Path],
    audio_path: Path,
    out_path: Path,
    score_volume: float = 0.16,
) -> Path:
    """Concat clips keeping dialogue/SFX, then mix one film score underneath."""
    if not video_paths:
        raise ValueError("birleştirilecek video yok")
    for p in video_paths:
        if not p.exists():
            raise FileNotFoundError(f"video yok: {p}")
    if not audio_path.exists():
        raise FileNotFoundError(f"film müziği yok: {audio_path}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    work = out_path.parent / f"_cinema_mux_{out_path.stem}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        normalized: list[Path] = []
        for i, p in enumerate(video_paths):
            dest = work / f"clip_{i:03d}.mp4"
            _normalize_clip_keep_audio(p, dest)
            normalized.append(dest)

        list_file = work / "concat.txt"
        lines = []
        for p in normalized:
            esc = str(p.resolve()).replace("'", r"'\''")
            lines.append(f"file '{esc}'")
        list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

        concat = work / "concat.mp4"
        cmd1 = [
            _ffmpeg(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            str(concat),
        ]
        r1 = subprocess.run(cmd1, capture_output=True, text=True)
        if r1.returncode != 0 or not concat.exists():
            raise RuntimeError(f"video birleştirme başarısız: {(r1.stderr or '')[-600:]}")

        vol = max(0.02, min(0.6, float(score_volume)))
        cmd2 = [
            _ffmpeg(),
            "-y",
            "-i",
            str(concat),
            "-stream_loop",
            "-1",
            "-i",
            str(audio_path),
            "-filter_complex",
            (
                f"[1:a]volume={vol},aformat=sample_fmts=fltp:sample_rates=32000:channel_layouts=stereo[sc];"
                "[0:a]aformat=sample_fmts=fltp:sample_rates=32000:channel_layouts=stereo[dx];"
                "[dx][sc]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a]"
            ),
            "-map",
            "0:v:0",
            "-map",
            "[a]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            str(out_path),
        ]
        r2 = subprocess.run(cmd2, capture_output=True, text=True)
        if r2.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"film müziği karışımı başarısız: {(r2.stderr or '')[-600:]}")
        return out_path
    finally:
        shutil.rmtree(work, ignore_errors=True)
