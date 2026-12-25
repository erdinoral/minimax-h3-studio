"""LRCLIB synced lyrics lookup — same free API used by LRCGET.

https://lrclib.net/docs
https://github.com/tranxuanthang/lrcget
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

import httpx

LRCLIB_BASE = "https://lrclib.net"
# Required by LRCLIB for anonymous clients (same spirit as LRCGET).
USER_AGENT = (
    "MiniMax-H3-Studio/1.0 "
    "(https://github.com/erdinoral/minimax-h3-studio; lyrics via LRCLIB)"
)


def guess_artist_title(filename: str) -> tuple[str, str]:
    """Parse 'Artist - Title.ext' / 'Artist – Title' from a file name."""
    stem = Path(filename or "").stem.strip()
    if not stem:
        return "", ""
    stem = re.sub(r"[\s._-]*\(\d+\)\s*$", "", stem).strip()
    for sep in (" - ", " – ", " — ", " _ ", " ~ "):
        if sep in stem:
            left, right = stem.split(sep, 1)
            artist, title = left.strip(), right.strip()
            # Drop common track-number prefixes on title: "01 Title"
            title = re.sub(r"^\d{1,3}[\s._-]+", "", title).strip()
            if artist and title:
                return artist, title
    # "01. Artist - Title" already handled; bare title only
    title = re.sub(r"^\d{1,3}[\s._-]+", "", stem).strip()
    return "", title


def probe_audio_tags(path: Path) -> dict[str, str]:
    """Read title/artist/album from container tags via ffprobe (best-effort)."""
    exe = shutil.which("ffprobe")
    if not exe or not path.exists():
        return {}
    cmd = [
        exe,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_entries",
        "format_tags=title,artist,album,ARTIST,TITLE,ALBUM",
        str(path),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not (r.stdout or "").strip():
        return {}
    try:
        import json

        data = json.loads(r.stdout)
    except Exception:
        return {}
    tags = (data.get("format") or {}).get("tags") or {}
    # Keys are often Title / ARTIST depending on container
    def _get(*keys: str) -> str:
        for k in keys:
            for tk, tv in tags.items():
                if tk.lower() == k.lower() and str(tv).strip():
                    return str(tv).strip()
        return ""

    return {
        "title": _get("title"),
        "artist": _get("artist"),
        "album": _get("album"),
    }


def resolve_track_meta(
    *,
    filename: str = "",
    audio_path: Optional[Path] = None,
    track_name: str = "",
    artist_name: str = "",
    album_name: str = "",
) -> dict[str, str]:
    """Merge explicit UI fields → file tags → filename guess."""
    track = (track_name or "").strip()
    artist = (artist_name or "").strip()
    album = (album_name or "").strip()
    if audio_path and audio_path.exists():
        tags = probe_audio_tags(audio_path)
        track = track or tags.get("title") or ""
        artist = artist or tags.get("artist") or ""
        album = album or tags.get("album") or ""
    if not track or not artist:
        g_artist, g_title = guess_artist_title(filename)
        artist = artist or g_artist
        track = track or g_title
    return {"track_name": track, "artist_name": artist, "album_name": album}


def _headers() -> dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Lrclib-Client": USER_AGENT,
        "Accept": "application/json",
    }


def _record_to_result(rec: dict[str, Any], *, via: str) -> dict[str, Any]:
    synced = (rec.get("syncedLyrics") or "").strip()
    plain = (rec.get("plainLyrics") or "").strip()
    if rec.get("instrumental") and not synced and not plain:
        return {
            "provider": f"lrclib:{via}",
            "text": "",
            "srt": "",
            "lrc": "",
            "instrumental": True,
            "trackName": rec.get("trackName") or rec.get("name") or "",
            "artistName": rec.get("artistName") or "",
            "albumName": rec.get("albumName") or "",
            "lrclibId": rec.get("id"),
        }
    # Prefer synced LRC (already supported by parse_lyric_cues)
    stored = synced or plain
    return {
        "provider": f"lrclib:{via}",
        "text": plain or _plain_from_lrc(synced),
        "srt": "",
        "lrc": synced,
        "lyrics": stored,
        "instrumental": bool(rec.get("instrumental")),
        "trackName": rec.get("trackName") or rec.get("name") or "",
        "artistName": rec.get("artistName") or "",
        "albumName": rec.get("albumName") or "",
        "lrclibId": rec.get("id"),
        "duration": rec.get("duration"),
    }


def _plain_from_lrc(lrc: str) -> str:
    lines: list[str] = []
    for raw in (lrc or "").splitlines():
        m = re.match(r"^\[\d+:\d+(?:[.:]\d+)?\]\s*(.*)$", raw.strip())
        if m:
            t = m.group(1).strip()
            if t:
                lines.append(t)
        elif raw.strip() and not raw.strip().startswith("["):
            lines.append(raw.strip())
    return "\n".join(lines)


def _duration_score(candidate: Any, want: Optional[float]) -> float:
    if want is None:
        return 0.0
    try:
        d = float(candidate)
    except (TypeError, ValueError):
        return 999.0
    return abs(d - float(want))


async def fetch_lrclib_lyrics(
    *,
    track_name: str,
    artist_name: str,
    duration_sec: Optional[float] = None,
    album_name: str = "",
) -> dict[str, Any]:
    """Fetch best lyrics from LRCLIB (get → search fallback)."""
    track = (track_name or "").strip()
    artist = (artist_name or "").strip()
    if not track or not artist:
        raise RuntimeError(
            "LRCLIB için şarkı adı + sanatçı gerekli "
            "(dosya adı 'Sanatçı - Şarkı.mp3' veya alanları doldur)"
        )

    params: dict[str, Any] = {
        "track_name": track,
        "artist_name": artist,
    }
    if album_name.strip():
        params["album_name"] = album_name.strip()
    if duration_sec and duration_sec > 0:
        params["duration"] = int(round(float(duration_sec)))

    async with httpx.AsyncClient(timeout=45.0, headers=_headers()) as client:
        # Exact signature match (±2s duration when provided)
        r = await client.get(f"{LRCLIB_BASE}/api/get", params=params)
        if r.status_code == 200:
            return _record_to_result(r.json(), via="get")
        if r.status_code == 429:
            retry = r.headers.get("Retry-After", "?")
            raise RuntimeError(f"LRCLIB rate limit — {retry}sn sonra tekrar dene")

        # Fuzzy search
        q = f"{artist} {track}".strip()
        sr = await client.get(
            f"{LRCLIB_BASE}/api/search",
            params={"q": q},
        )
        if sr.status_code == 429:
            retry = sr.headers.get("Retry-After", "?")
            raise RuntimeError(f"LRCLIB rate limit — {retry}sn sonra tekrar dene")
        if sr.status_code >= 400:
            raise RuntimeError(f"LRCLIB search {sr.status_code}: {sr.text[:200]}")
        rows = sr.json() if isinstance(sr.json(), list) else []
        if not rows:
            # Structured search
            sr2 = await client.get(
                f"{LRCLIB_BASE}/api/search",
                params={"track_name": track, "artist_name": artist},
            )
            rows = sr2.json() if sr2.status_code < 400 and isinstance(sr2.json(), list) else []

    if not rows:
        raise RuntimeError(f"LRCLIB’de bulunamadı: {artist} — {track}")

    # Prefer closest duration, then synced lyrics present
    ranked = sorted(
        rows,
        key=lambda rec: (
            0 if (rec.get("syncedLyrics") or "").strip() else 1,
            _duration_score(rec.get("duration"), duration_sec),
            0 if not rec.get("instrumental") else 1,
        ),
    )
    best = ranked[0]
    # If duration is way off (>8s) and we have duration, try next matches
    if duration_sec and ranked:
        close = [
            r
            for r in ranked
            if _duration_score(r.get("duration"), duration_sec) <= 8.0
        ]
        if close:
            best = close[0]
    return _record_to_result(best, via="search")
