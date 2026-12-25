"""Cinema studio library: named character/location refs bound from prompt text."""
from __future__ import annotations

import json
import re
import shutil
import time
import uuid
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any, Optional
from . import film_project

STUDIO_ROOT = Path(__file__).resolve().parent.parent
CINEMA_FILE = STUDIO_ROOT / "data" / "cinema.json"
FILMS_DIR = STUDIO_ROOT / "data" / "films"
LIBRARY_FILE = STUDIO_ROOT / "data" / "asset_library.json"
REFS_DIR = STUDIO_ROOT / "data" / "refs"
COMFY_INPUT_DIR = STUDIO_ROOT.parent / "app" / "input"
MUSIC_DIR = STUDIO_ROOT / "data" / "music"


def scrub_llm_control_tags(text: str) -> str:
    """Strip LLM-only [proje:] / cinema studio tags from H3 prompts."""
    t = str(text or "")
    if not t.strip():
        return ""
    t = re.sub(r"\[sinema stüdyosu\]\s*", "", t, flags=re.I)
    t = re.sub(r"\[proje:[^\]]*\]\s*", "", t, flags=re.I)
    t = re.sub(r"\[proje:[^\n\]]*", "", t, flags=re.I)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip(" \t\n\r:.—-")


def ref_file_exists(name: str) -> bool:
    """True if the Comfy/Studio ref image is still on disk."""
    n = Path(str(name or "")).name.strip()
    if not n:
        return False
    for folder in (REFS_DIR, COMFY_INPUT_DIR):
        p = folder / n
        try:
            if p.is_file() and p.stat().st_size > 32:
                return True
        except OSError:
            continue
    return False


def _unlink_retry(path: Path, attempts: int = 8) -> bool:
    if not path or str(path) in ("", ".", "None"):
        return True
    try:
        if not path.exists() or not path.is_file():
            return True
    except OSError:
        return True
    for attempt in range(attempts):
        try:
            path.unlink()
            return True
        except OSError:
            if attempt + 1 < attempts:
                time.sleep(0.12 * (attempt + 1))
    return False

SETUP_HINTS: dict[str, dict[str, str]] = {
    "look": {
        "feature": "cinematic feature-film look, composed wide and medium shots, motivated camera moves, theatrical blocking",
        "handheld": "intimate handheld documentary energy, micro-shake, follow-focus, lived-in framing",
        "documentary": "observational documentary cinematography, natural light bias, unobtrusive camera",
        "commercial": "high-end commercial cinematography, glossy product-grade lighting, precise art direction",
        "music_video": "music-video cinematic, rhythmic cutting energy, stylized lighting, bold graphic frames",
        "anamorphic": "anamorphic feature look, oval bokeh, horizontal flares, widescreen compression",
        "found_footage": "found-footage / camcorder aesthetic, raw diegetic camera, imperfect exposure",
        "noir": "classic noir cinematic, high-contrast shadows, wet streets, moral twilight",
        "golden": "golden-hour romantic cinematic, long warm rims, honeyed atmosphere",
        "retro_80s": "1980s cinematic, neon practicals, analog video-era energy, synth-night streets",
        # MiniMax Hub style skills → portable visual locks (no Hub canvas tools)
        "mm_product_ad": (
            "minimalist premium product-ad film, Apple-like clean negative space, hero product "
            "clarity, soft studio key with optional dark rim light or white-tech field, "
            "precise camera language, no talking-head KOC, no cluttered lifestyle montage"
        ),
        "mm_3d_anim": (
            "Pixar-inspired stylized 3D cartoon short, C4D+Octane look, appealing geometric "
            "simplification, warm subsurface-scattering skin, squash-and-stretch performance, "
            "not photoreal live-action, not flat 2D anime"
        ),
        "mm_papercraft": (
            "handmade papercraft stop-motion explainer, layered paper diorama, cut-paper "
            "characters and props, tactile miniature depth, soft practical light on paper edges"
        ),
        "mm_brand_promo": (
            "polished brand promo short, clear product/capability beats, use-case clarity, "
            "confident camera, strong final CTA framing, authorized brand look only"
        ),
        "mm_mv_lyrics": (
            "stylized music-video with beat-reactive lyric typography energy, bold graphic "
            "frames, emotional lighting, performance-ready composition; silent visual bed "
            "(no generated score unless requested)"
        ),
        "mm_coop_game": (
            "two-player co-op game menu / opening cinematic, coordinated UI cards and buttons, "
            "character select energy, game-UI typography, playful interactive motion"
        ),
        "mm_paper_collage": (
            "tactile paper-collage explainer, halftone textures, cut-and-paste surreal sets, "
            "stop-motion paper movement, collage SFX focus; prefer non_diegetic_music: N/A"
        ),
        "mm_handdrawn_live": (
            "surreal fusion of rough glowing hand-drawn animation (crayon/chalk/pencil jitter) "
            "with live-action space; clear physical contact in first seconds, continuous morph "
            "of one entity, delayed handheld chase camera; cute/nostalgic tone, not horror"
        ),
    },
    "camera": {
        "35mm": "shot on 35mm spherical cinema lenses, natural falloff, classic motion-picture texture",
        "anamorphic2x": "shot on 2x anamorphic cinema lenses, widescreen squeeze, oval highlights",
        "16mm": "shot on 16mm, grain, slightly softer contrast, documentary texture",
        "imax65": "large-format 65mm / IMAX scale, ultra-resolved landscapes, majestic framing",
        "steadicam": "smooth Steadicam / gimbal move, floating follow through space",
        "handheld": "handheld camera, operator breathing, reactive reframing",
        "drone": "aerial drone cinematography, sweeping establishing moves",
        "iphone": "shot on iPhone cinematic mode, contemporary phone-camera look",
        "gopro": "action-cam wide FOV, helmet/body-mounted energy",
        "crane": "crane / jib cinematic move, rising or descending reveal",
    },
    "palette": {
        "teal_orange": "teal-and-orange cinematic grade, complementary skin warmth against cool shadows",
        "noir": "high-contrast noir grade, crushed blacks, silver highlights",
        "warm": "warm amber grade, golden midtones, cozy tungsten bias",
        "cold": "cold steel-blue grade, desaturated shadows, winter air",
        "neon": "neon night palette, magenta/cyan practicals, wet-street reflections",
        "pastel": "soft pastel grade, lifted blacks, gentle contrast",
        "bleach": "bleach-bypass look, retained silver, harsh contrast, muted color",
        "golden_hour": "golden-hour color, long warm highlights, honeyed rims",
        "kodak": "Kodak motion-picture color, rich reds, creamy skin, filmic density",
        "rec709": "clean Rec.709 broadcast grade, neutral contrast, accurate color",
    },
    "lighting": {
        "natural": "natural available light, motivated windows and sky, no studio fill",
        "studio": "controlled studio lighting, soft key, shaped rim, clean negative fill",
        "neon": "neon and practical signage as key light, colored spill on faces",
        "candle": "candlelight / firelight, warm flicker, deep falloff",
        "overcast": "soft overcast daylight, low-contrast wrap, muted speculars",
        "hard_sun": "hard sunlight, sharp shadows, high-contrast noon look",
        "moonlight": "moonlight night exterior, cool key, deep underexposure",
        "volumetric": "volumetric god-rays / haze, visible beams through atmosphere",
        "practical": "practical-lit interior, lamps and screens as motivated sources",
    },
    "era": {
        "1920s": "1920s period production design, costumes and architecture of the era",
        "1950s": "1950s period look, mid-century wardrobe, cars, interiors",
        "1970s": "1970s period look, earth tones, analog texture, era-correct wardrobe",
        "1980s": "1980s period look, neon practicals, era wardrobe and set dressing",
        "1990s": "1990s period look, early-digital mixed with analog, era fashion",
        "2000s": "early-2000s period look, millennial fashion and interiors",
        "present": "present-day contemporary world, current fashion and technology",
        "near_future": "near-future world, plausible tech and architecture, not space opera",
        "medieval": "medieval period, pre-industrial materials, torch and daylight",
        "ancient": "ancient-world period production design, stone, bronze, linen",
    },
    "style": {
        "realistic": "photorealistic live-action cinematography, natural skin texture, realistic reflections, film grain",
        "anime": "high-end Japanese 2D anime cinematic, cel shading, sakuga motion, detailed painted backgrounds — not live-action",
        "disney": "Disney/Pixar-quality 3D character animation, appealing proportions, stylized (not photoreal) faces, studio lighting",
        "game": "AAA video-game cinematic (Unreal Engine 5), ray-traced lighting, game-character look",
        "arcane": (
            "Arcane / Fortiche painterly 3D animation, hand-painted textures, "
            "hybrid 2D-3D look, brushstroke lighting, stylized faces — not photoreal, not flat anime"
        ),
        "cgi_3d": "premium 3D CGI animation, physically based rendering, cinematic studio lighting — not live-action",
        "comic": "stylized comic-book cinematic, inked linework, graphic color blocking",
        "illustration": "illustrated storybook cinematic, painterly 2D, storybook lighting",
        "oil_paint": "oil-painting cinematic, visible brushwork, classical canvas texture",
        "clay": "claymation / stop-motion look, tactile miniature sets",
        "found_footage": "found-footage live-action, diegetic camera, raw documentary capture",
    },
    "purpose": {
        "short_film": "narrative short-film pacing and blocking",
        "music_video": "music-video performance energy, rhythmic visual beats, lip-sync-ready framing",
        "ad": "advertising-spot pacing, product-clear hero shots",
        "trailer": "trailer pacing, hook shots, escalating energy",
        "social": "social-clip pacing, punchy short-form framing",
        "documentary": "documentary observational pacing",
        "intro": "title-sequence / intro pacing",
        "outro": "end-credits / outro pacing",
    },
}

_DEFAULT_SETUP: dict[str, str] = {
    "look": "auto",
    "camera": "auto",
    "palette": "auto",
    "lighting": "auto",
    "era": "auto",
    "purpose": "auto",
    "style": "auto",
}

_DEFAULT_AUDIO: dict[str, str] = {
    "mode": "film",
    "score_id": "",
    "score_name": "",
    "voice_lang": "English",
    "last_batch": "",
}

MAX_ASSET_IMAGES = 5

_EMPTY: dict[str, Any] = {
    "film_id": "",
    "title": "",
    "script": "",
    "role_script": "",
    "shots": [],
    "setup": dict(_DEFAULT_SETUP),
    "audio": dict(_DEFAULT_AUDIO),
    "duration": 5,
    "quality": "720",
    "steps": 20,
    "seed": -1,
    "seed_lock": False,
    "characters": [],
    "locations": [],
    "creatures": [],
    "film_plan": None,
    "updated_at": 0,
}


def _now() -> float:
    return time.time()


def _clean_audio(raw: Any) -> dict[str, str]:
    src = raw if isinstance(raw, dict) else {}
    mode = str(src.get("mode") or "film").strip().lower() or "film"
    if mode not in ("film", "silent"):
        mode = "film"
    out = {
        "mode": mode,
        "score_id": str(src.get("score_id") or "").strip(),
        "score_name": str(src.get("score_name") or "").strip(),
        "voice_lang": str(src.get("voice_lang") or "English").strip() or "English",
        "last_batch": str(src.get("last_batch") or "").strip(),
    }
    muxed = str(src.get("auto_muxed") or "").strip()
    if muxed:
        out["auto_muxed"] = muxed
    return out


def _clean_setup(raw: Any) -> dict[str, str]:
    src = raw if isinstance(raw, dict) else {}
    out = dict(_DEFAULT_SETUP)
    for key in _DEFAULT_SETUP:
        val = str(src.get(key) or "auto").strip().lower() or "auto"
        out[key] = val
    return out


def _clean_shot(item: Any, index: int = 0) -> dict[str, Any]:
    if isinstance(item, str):
        item = {"text": item}
    if not isinstance(item, dict):
        item = {}
    text = str(item.get("text") or item.get("prompt") or item.get("h3Prompt") or "").strip()
    mode = str(item.get("mode") or "").strip().lower()
    if mode in ("continue", "devam", "i2v", "last_frame"):
        mode = "continue"
    else:
        mode = "t2v"
    sid = str(item.get("id") or "").strip() or str(uuid.uuid4())
    return {"id": sid, "text": text, "mode": mode, "index": index, **film_project.clean_shot(item)}


def split_shots(script: str) -> list[str]:
    raw = (script or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    if re.search(r"\n\s*---\s*\n", raw):
        parts = re.split(r"\n\s*---\s*\n", raw)
    elif re.search(r"(?im)^\s*(shot|sahne|clip)\s*\d+\s*[:.\-]", raw):
        parts = re.split(r"(?im)(?=^\s*(?:shot|sahne|clip)\s*\d+\s*[:.\-])", raw)
    else:
        parts = re.split(r"\n\s*\n+", raw)
    out = []
    for p in parts:
        t = (p or "").strip()
        if t:
            out.append(t)
    return out


def _migrate_shots(data: dict[str, Any]) -> list[dict[str, Any]]:
    raw = data.get("shots")
    if isinstance(raw, list):
        cleaned = [_clean_shot(item, i) for i, item in enumerate(raw)]
        # Keep explicit shot rows (even empty drafts). Only fall back to script when
        # the shots key is missing — legacy saves stored script only.
        if cleaned or "shots" in data:
            return cleaned
    texts = split_shots(str(data.get("script") or ""))
    return [
        _clean_shot({"text": t, "mode": "t2v" if i == 0 else "continue"}, i)
        for i, t in enumerate(texts)
    ]


def load() -> dict[str, Any]:
    if not CINEMA_FILE.is_file():
        return json.loads(json.dumps(_EMPTY))
    try:
        data = json.loads(CINEMA_FILE.read_text(encoding="utf-8"))
    except Exception:
        return json.loads(json.dumps(_EMPTY))
    if not isinstance(data, dict):
        return json.loads(json.dumps(_EMPTY))
    data.setdefault("film_id", "")
    data.setdefault("title", "")
    data.setdefault("script", "")
    data.setdefault("role_script", "")
    data.setdefault("characters", [])
    data.setdefault("locations", [])
    data.setdefault("creatures", [])
    if not isinstance(data["characters"], list):
        data["characters"] = []
    if not isinstance(data["locations"], list):
        data["locations"] = []
    if not isinstance(data["creatures"], list):
        data["creatures"] = []
    data["setup"] = _clean_setup(data.get("setup"))
    data["audio"] = _clean_audio(data.get("audio"))
    data["shots"] = _migrate_shots(data)
    try:
        data["duration"] = int(data.get("duration") or 5)
    except (TypeError, ValueError):
        data["duration"] = 5
    data["quality"] = str(data.get("quality") or "720")
    try:
        data["steps"] = int(data.get("steps") or 20)
    except (TypeError, ValueError):
        data["steps"] = 20
    try:
        data["seed"] = int(data.get("seed") if data.get("seed") is not None else -1)
    except (TypeError, ValueError):
        data["seed"] = -1
    data["seed_lock"] = bool(data.get("seed_lock"))
    if not data.get("script"):
        data["script"] = "\n\n---\n\n".join(s["text"] for s in data["shots"] if s.get("text"))
    fp = data.get("film_plan")
    data["film_plan"] = _clean_film_plan(fp) if isinstance(fp, dict) else None
    return data


def save(
    data: dict[str, Any],
    *,
    replace_asset_keys: Optional[set[str]] = None,
) -> dict[str, Any]:
    prev: dict[str, Any] = {}
    if CINEMA_FILE.is_file():
        try:
            raw_prev = json.loads(CINEMA_FILE.read_text(encoding="utf-8"))
            if isinstance(raw_prev, dict):
                prev = raw_prev
        except Exception:
            prev = {}
    if "shots" not in data:
        data = {**data, "shots": prev.get("shots") or []}
    if "setup" not in data:
        data = {**data, "setup": prev.get("setup")}
    if "audio" not in data:
        data = {**data, "audio": prev.get("audio")}
    for key in ("duration", "quality", "steps"):
        if key not in data and prev.get(key) is not None:
            data = {**data, key: prev.get(key)}
    shots = [_clean_shot(x, i) for i, x in enumerate(data.get("shots") or [])]
    for shot in shots:
        film_project.freeze(shot, data)
    script = str(data.get("script") or "").strip()
    if shots:
        script = "\n\n---\n\n".join(s["text"] for s in shots if s.get("text"))
    try:
        duration = int(data.get("duration") or 5)
    except (TypeError, ValueError):
        duration = 5
    try:
        steps = int(data.get("steps") or 20)
    except (TypeError, ValueError):
        steps = 20
    try:
        seed = int(
            data["seed"] if "seed" in data and data.get("seed") is not None else prev.get("seed", -1)
        )
    except (TypeError, ValueError):
        seed = -1
    seed_lock = bool(
        data["seed_lock"] if "seed_lock" in data else prev.get("seed_lock")
    )
    fid = str(data.get("film_id") or prev.get("film_id") or "").strip() or uuid.uuid4().hex[:10]

    # Explicit wipe flags from DELETE / post-delete PUT (must beat empty-list race guard)
    replace_keys = set(replace_asset_keys or [])
    if data.get("replace_characters") or data.get("_replace_characters"):
        replace_keys.add("characters")
    if data.get("replace_locations") or data.get("_replace_locations"):
        replace_keys.add("locations")
    if data.get("replace_creatures") or data.get("_replace_creatures"):
        replace_keys.add("creatures")

    def _merge_assets(kind: str, incoming: Any) -> list[dict[str, Any]]:
        """Keep prior assets when a stale UI save sends [] for the same film."""
        _, key = asset_kind_key(kind)
        prev_items = prev.get(key) or []
        prev_by_id = {
            str(x.get("id") or ""): x
            for x in prev_items
            if isinstance(x, dict) and x.get("id")
        }
        incoming_list = [x for x in (incoming or []) if isinstance(x, dict) or isinstance(x, str)]
        same_film = str(data.get("film_id") or "").strip() == str(prev.get("film_id") or "").strip()
        # Intentional replace (delete last card / explicit wipe) — trust incoming, even [].
        if key in replace_keys:
            cleaned_forced: list[dict[str, Any]] = []
            for x in incoming_list:
                row = _clean_asset(x, kind)
                old = prev_by_id.get(str(row.get("id") or ""))
                if old and not (row.get("images") or []):
                    old_imgs = _clean_images(old, str(old.get("name") or row.get("name") or ""))
                    if old_imgs:
                        row["images"] = old_imgs
                        row["image"] = old_imgs[0].get("file") or ""
                        row["url"] = old_imgs[0].get("url") or ""
                cleaned_forced.append(row)
            return cleaned_forced
        # Empty payload on same film = almost always a race (close before load / sheet attach).
        # Intentional wipe uses DELETE with replace_asset_keys, or replace_* flags on PUT.
        if not incoming_list and prev_items and same_film:
            return [
                _clean_asset(x, kind)
                for x in prev_items
                if isinstance(x, dict)
            ]
        cleaned: list[dict[str, Any]] = []
        for x in incoming_list:
            row = _clean_asset(x, kind)
            old = prev_by_id.get(str(row.get("id") or ""))
            if old and not (row.get("images") or []):
                old_imgs = _clean_images(old, str(old.get("name") or row.get("name") or ""))
                if old_imgs:
                    row["images"] = old_imgs
                    row["image"] = old_imgs[0].get("file") or ""
                    row["url"] = old_imgs[0].get("url") or ""
            cleaned.append(row)
        return cleaned

    out = {
        "film_id": fid,
        "title": str(data.get("title") or ""),
        "script": script,
        "role_script": str(
            data["role_script"] if "role_script" in data else (prev.get("role_script") or "")
        ),
        "shots": shots,
        "setup": _clean_setup(data.get("setup")),
        "audio": _clean_audio(data.get("audio")),
        "duration": duration,
        "quality": str(data.get("quality") or "720"),
        "steps": steps,
        "seed": seed,
        "seed_lock": seed_lock,
        "characters": _merge_assets("character", data.get("characters")),
        "locations": _merge_assets("location", data.get("locations")),
        "creatures": _merge_assets("creature", data.get("creatures")),
        "updated_at": _now(),
    }
    outline = data.get("shotOutline")
    if outline is None:
        outline = prev.get("shotOutline")
    if isinstance(outline, list) and outline:
        out["shotOutline"] = outline
    CINEMA_FILE.parent.mkdir(parents=True, exist_ok=True)
    CINEMA_FILE.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    _archive_film(out)
    return out


def _slug(name: str) -> str:
    s = (name or "").strip().lower()
    s = s.translate(
        str.maketrans(
            {
                "ç": "c",
                "ğ": "g",
                "ı": "i",
                "ö": "o",
                "ş": "s",
                "ü": "u",
                "â": "a",
                "î": "i",
                "û": "u",
            }
        )
    )
    s = re.sub(r"[^a-z0-9]+", "", s)
    return s or "asset"


def _clean_images(item: dict[str, Any], name: str) -> list[dict[str, str]]:
    slug = _slug(name)
    raw = item.get("images")
    rows: list[dict[str, str]] = []
    if isinstance(raw, list) and raw:
        for x in raw:
            if isinstance(x, str) and x.strip():
                file = x.strip()
                rows.append({"file": file, "url": f"/api/refs/{file}"})
            elif isinstance(x, dict):
                file = str(x.get("file") or x.get("image") or "").strip()
                if not file:
                    continue
                url = str(x.get("url") or f"/api/refs/{file}").strip()
                rows.append({"file": file, "url": url})
    else:
        image = str(item.get("image") or "").strip()
        if image:
            rows.append(
                {
                    "file": image,
                    "url": str(item.get("url") or f"/api/refs/{image}"),
                }
            )
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for i, row in enumerate(rows[:MAX_ASSET_IMAGES]):
        file = row["file"]
        if file in seen:
            continue
        seen.add(file)
        out.append(
            {
                "name": f"{slug}{len(out) + 1}",
                "file": file,
                "url": row.get("url") or f"/api/refs/{file}",
            }
        )
        if len(out) >= MAX_ASSET_IMAGES:
            break
    return out



def asset_kind_key(kind: str) -> tuple[str, str]:
    """Normalize kind -> (singular, plural list key)."""
    k = str(kind or "").strip().lower()
    if k in ("location", "locations", "loc", "place"):
        return "location", "locations"
    if k in ("creature", "creatures", "monster", "beast", "canavar", "yaratik", "yaratık"):
        return "creature", "creatures"
    return "character", "characters"

def _clean_asset(item: Any, kind: str) -> dict[str, Any]:
    if not isinstance(item, dict):
        item = {}
    kind, _ = asset_kind_key(kind)
    name = str(item.get("name") or "").strip()
    trigger = str(item.get("trigger") or "").strip()
    notes = str(item.get("notes") or item.get("description") or "").strip()
    aid = str(item.get("id") or "").strip() or str(uuid.uuid4())
    images = _clean_images(item, name)
    first = images[0] if images else {}
    out: dict[str, Any] = {
        "id": aid,
        "kind": kind,
        "name": name,
        "trigger": trigger or name,
        "images": images,
        "image": first.get("file") or "",
        "url": first.get("url") or "",
        "notes": notes,
        "voice": str(item.get("voice") or "").strip(),
        "identity_id": str(item.get("identity_id") or aid),
        "appearance": str(item.get("appearance") or "Ana görünüm"),
    }
    lib_id = str(item.get("library_id") or "").strip()
    if lib_id:
        out["library_id"] = lib_id
    if kind == "character":
        out["lora_id"] = str(item.get("lora_id") or "").strip()
        try:
            out["lora_strength"] = float(item.get("lora_strength") or 0.8)
        except (TypeError, ValueError):
            out["lora_strength"] = 0.8
    return out


def new_asset(kind: str, **fields: Any) -> dict[str, Any]:
    fields = dict(fields)
    fields["id"] = str(uuid.uuid4())
    return _clean_asset(fields, kind)


def upsert_asset(kind: str, asset: dict[str, Any]) -> dict[str, Any]:
    data = load()
    kind, key = asset_kind_key(kind)
    cleaned = _clean_asset(asset, kind)
    items = data[key]
    idx = next((i for i, x in enumerate(items) if str(x.get("id") or "") == cleaned["id"]), -1)
    if idx >= 0:
        items[idx] = cleaned
    else:
        items.append(cleaned)
    data[key] = items
    save(data)
    return cleaned


def _empty_library() -> dict[str, Any]:
    return {"characters": [], "locations": [], "creatures": [], "updated_at": 0}


def load_library() -> dict[str, Any]:
    if not LIBRARY_FILE.is_file():
        return _empty_library()
    try:
        raw = json.loads(LIBRARY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return _empty_library()
    if not isinstance(raw, dict):
        return _empty_library()
    out = _empty_library()
    out["characters"] = [
        _clean_asset(x, "character") for x in (raw.get("characters") or []) if isinstance(x, dict)
    ]
    out["locations"] = [
        _clean_asset(x, "location") for x in (raw.get("locations") or []) if isinstance(x, dict)
    ]
    out["creatures"] = [
        _clean_asset(x, "creature") for x in (raw.get("creatures") or []) if isinstance(x, dict)
    ]
    out["updated_at"] = raw.get("updated_at") or 0
    return out


def save_library(data: dict[str, Any]) -> dict[str, Any]:
    out = {
        "characters": [
            _clean_asset(x, "character") for x in (data.get("characters") or []) if isinstance(x, dict)
        ],
        "locations": [
            _clean_asset(x, "location") for x in (data.get("locations") or []) if isinstance(x, dict)
        ],
        "creatures": [
            _clean_asset(x, "creature") for x in (data.get("creatures") or []) if isinstance(x, dict)
        ],
        "updated_at": _now(),
    }
    LIBRARY_FILE.parent.mkdir(parents=True, exist_ok=True)
    LIBRARY_FILE.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def list_library(kind: Optional[str] = None) -> dict[str, Any]:
    lib = load_library()
    k, _ = asset_kind_key(kind) if kind else ("", "")
    if k == "character":
        return {"characters": lib["characters"], "locations": [], "creatures": []}
    if k == "location":
        return {"characters": [], "locations": lib["locations"], "creatures": []}
    if k == "creature":
        return {"characters": [], "locations": [], "creatures": lib.get("creatures") or []}
    return lib


def upsert_library_asset(kind: str, asset: dict[str, Any]) -> dict[str, Any]:
    """Save/update a character or location in the global library (survives film switches)."""
    k, key = asset_kind_key(kind)
    cleaned = _clean_asset(asset, k)
    # Prefer stable library id; keep source film id as film_asset_id
    film_id = str(cleaned.get("id") or "").strip()
    lib_id = str(asset.get("library_id") or asset.get("id") or "").strip() or film_id or str(uuid.uuid4())
    cleaned["id"] = lib_id
    if film_id and film_id != lib_id:
        cleaned["film_asset_id"] = film_id
    lib = load_library()
    items = list(lib.get(key) or [])
    idx = next((i for i, x in enumerate(items) if str(x.get("id") or "") == lib_id), -1)
    if idx < 0:
        # Match by name (case-insensitive) to avoid duplicates
        name_l = cleaned["name"].strip().lower()
        if name_l:
            idx = next(
                (
                    i
                    for i, x in enumerate(items)
                    if str(x.get("name") or "").strip().lower() == name_l
                ),
                -1,
            )
            if idx >= 0:
                cleaned["id"] = str(items[idx].get("id") or lib_id)
    if idx >= 0:
        # Merge images: keep unique files, new first
        old_imgs = list(items[idx].get("images") or [])
        new_imgs = list(cleaned.get("images") or [])
        seen: set[str] = set()
        merged: list[dict[str, Any]] = []
        for im in new_imgs + old_imgs:
            if not isinstance(im, dict):
                continue
            f = str(im.get("file") or "").strip()
            if not f or f in seen:
                continue
            seen.add(f)
            merged.append(im)
            if len(merged) >= MAX_ASSET_IMAGES:
                break
        cleaned["images"] = merged
        if merged:
            cleaned["image"] = merged[0].get("file") or ""
            cleaned["url"] = merged[0].get("url") or ""
        items[idx] = cleaned
    else:
        items.append(cleaned)
    lib[key] = items
    save_library(lib)
    return cleaned


def delete_library_asset(kind: str, asset_id: str) -> bool:
    k, key = asset_kind_key(kind)
    aid = str(asset_id or "").strip()
    if not aid:
        return False
    lib = load_library()
    before = len(lib.get(key) or [])
    lib[key] = [x for x in (lib.get(key) or []) if str(x.get("id") or "") != aid]
    if len(lib[key]) == before:
        return False
    save_library(lib)
    return True


def save_film_asset_to_library(kind: str, asset_id: str) -> dict[str, Any]:
    k, key = asset_kind_key(kind)
    aid = str(asset_id or "").strip()
    data = load()
    found = next((x for x in (data.get(key) or []) if str(x.get("id") or "") == aid), None)
    if not found:
        raise ValueError("asset yok")
    payload = dict(found)
    payload["library_id"] = str(found.get("library_id") or found.get("id") or "")
    saved = upsert_library_asset(k, payload)
    # Mark film card as linked
    found["library_id"] = saved["id"]
    update_asset(k, aid, {"library_id": saved["id"]})
    return saved


def pull_library_to_film(kind: str, library_id: str) -> dict[str, Any]:
    """Copy a library asset into the active film (new film-local id)."""
    k, key = asset_kind_key(kind)
    lid = str(library_id or "").strip()
    lib = load_library()
    found = next((x for x in (lib.get(key) or []) if str(x.get("id") or "") == lid), None)
    if not found:
        raise ValueError("kütüphanede yok")
    data = load()
    # If already in film (same library_id or same name+images), return existing
    for x in data.get(key) or []:
        if str(x.get("library_id") or "") == lid:
            return _clean_asset(x, k)
        if (
            str(x.get("name") or "").strip().lower() == str(found.get("name") or "").strip().lower()
            and str(x.get("image") or "") == str(found.get("image") or "")
        ):
            return _clean_asset(x, k)
    payload = dict(found)
    payload.pop("id", None)
    payload["library_id"] = lid
    payload["id"] = str(uuid.uuid4())
    return upsert_asset(k, payload)


def update_asset(kind: str, asset_id: str, fields: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Patch an existing card in one load/save. Never re-creates a deleted id."""
    aid = str(asset_id or "").strip()
    if not aid:
        return None
    data = load()
    kind, key = asset_kind_key(kind)
    items = data[key]
    idx = next((i for i, x in enumerate(items) if str(x.get("id") or "") == aid), -1)
    if idx < 0:
        return None
    merged = {**(items[idx] if isinstance(items[idx], dict) else {}), **(fields or {})}
    merged["id"] = aid
    cleaned = _clean_asset(merged, kind)
    # Preserve library_id if set
    if fields and "library_id" in fields:
        cleaned["library_id"] = str(fields.get("library_id") or "")
    elif isinstance(items[idx], dict) and items[idx].get("library_id"):
        cleaned["library_id"] = str(items[idx].get("library_id") or "")
    items[idx] = cleaned
    data[key] = items
    save(data)
    return cleaned


def delete_asset(kind: str, asset_id: str) -> bool:
    data = load()
    kind, key = asset_kind_key(kind)
    aid = str(asset_id or "").strip()
    removed = [x for x in data[key] if str(x.get("id") or "") == aid]
    before = len(data[key])
    data[key] = [x for x in data[key] if str(x.get("id") or "") != aid]
    if len(data[key]) == before:
        return False
    # Must replace this key — empty list after deleting the last card must stick
    # (default save() would resurrect prev items when incoming is []).
    save(data, replace_asset_keys={key})
    keep_files = {
        Path(str(image.get("file"))).name
        for item in data[key]
        for image in item.get("images") or []
        if isinstance(image, dict) and image.get("file")
    }
    for item in data[key]:
        if item.get("image"):
            keep_files.add(Path(str(item["image"])).name)
    for item in removed:
        images = list(item.get("images") or [])
        if item.get("image"):
            images.append({"file": item["image"]})
        for image in images:
            if not isinstance(image, dict):
                continue
            filename = image.get("file") or image.get("name")
            if not filename:
                continue
            name = Path(str(filename)).name
            if name in keep_files:
                continue
            for path in (REFS_DIR / name, COMFY_INPUT_DIR / name):
                if path.exists():
                    _unlink_retry(path)
    return True


def _hit_token(text: str, value: str) -> bool:
    token = (value or "").strip()
    if not token or len(token) < 2:
        return False
    escaped = re.escape(token)
    pat = rf"(?i)(?:@{escaped}|(?<!\w){escaped}(?!\w))"
    return re.search(pat, text or "") is not None


def asset_mentioned(text: str, asset: dict[str, Any]) -> bool:
    if _hit_token(text, asset.get("trigger") or "") or _hit_token(text, asset.get("name") or ""):
        return True
    for im in asset.get("images") or []:
        if isinstance(im, dict) and _hit_token(text, im.get("name") or ""):
            return True
    return False


def mentioned_images(text: str, asset: dict[str, Any]) -> list[dict[str, str]]:
    imgs = [
        x
        for x in (asset.get("images") or [])
        if isinstance(x, dict) and x.get("file") and ref_file_exists(str(x.get("file")))
    ]
    if not imgs:
        return []
    specific = [im for im in imgs if _hit_token(text, im.get("name") or "")]
    if specific:
        return specific
    if _hit_token(text, asset.get("trigger") or "") or _hit_token(text, asset.get("name") or ""):
        return imgs
    return []


def match_prompt(text: str, lib: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
    lib = lib or load()
    hits: list[dict[str, Any]] = []
    seen: set[str] = set()
    for kind, key in (("character", "characters"), ("creature", "creatures"), ("location", "locations")):
        for raw in lib.get(key) or []:
            item = _clean_asset(raw, kind)
            if not asset_mentioned(text, item):
                continue
            uid = item.get("id") or item.get("image") or item.get("name")
            if uid in seen:
                continue
            seen.add(uid)
            hits.append(item)
    return hits[:9]



def reference_role_text(kind: str, name: str = "", *, extra: str = "") -> str:
    """Library stills are identity / set bibles — never the filmed frame itself.

    Character and creature cards are often multi-panel collages. Using them as the
    video composition produces nonsense panels in the shot. When an asset is
    called, extract who/what/where from the still and invent a cinematic scene.
    """
    label = (name or "this subject").strip()
    k = (kind or "").strip().lower()
    bit = f" {extra.strip()}" if (extra or "").strip() else ""
    if k == "character":
        return (
            f"CHARACTER REFERENCE SHEET for {label} only — may be a multi-panel collage. "
            f"Extract face, body, hair, and wardrobe identity from it.{bit} "
            f"NEVER treat this image as the video frame, storyboard, or scene layout; "
            f"do not show collage panels, borders, or sheet layout in the video. "
            f"Film a real cinematic shot of {label} matching that identity."
        )
    if k == "creature":
        return (
            f"CREATURE REFERENCE SHEET for {label} only — may be a multi-panel collage. "
            f"Extract species, anatomy, scales/markings, and silhouette from it.{bit} "
            f"NEVER treat this image as the video frame or paste the sheet into the shot. "
            f"Film a real cinematic shot of {label} matching that creature identity."
        )
    if k == "location":
        return (
            f"LOCATION / SET REFERENCE for {label} only. "
            f"Match architecture, materials, light, weather, and place mood.{bit} "
            f"Camera angle and framing may change freely — do NOT clone this photo as the frame. "
            f"Build a living cinematic space based on that place."
        )
    return (
        f"Visual identity reference for {label} only — not the video frame; "
        f"do not paste or collage this image into the shot.{bit}"
    )


def annotate_prompt(text: str, hits: list[dict[str, Any]], bound_images: Optional[list[dict[str, Any]]] = None) -> str:
    prompt = (text or "").strip()
    if not hits and not bound_images:
        return prompt
    lines = []
    pic_i = 0
    used_files: set[str] = set()
    image_rows = list(bound_images or [])
    if not image_rows:
        for h in hits:
            for im in h.get("images") or []:
                if isinstance(im, dict) and im.get("file"):
                    image_rows.append({**im, "asset": h})
    for row in image_rows:
        file = str(row.get("file") or "").strip()
        if not file or file in used_files:
            continue
        used_files.add(file)
        pic_i += 1
        h = row.get("asset") or {}
        label = h.get("name") or row.get("name") or "ref"
        call = row.get("name") or label
        notes = (h.get("notes") or "").strip()
        voice = (h.get("voice") or "").strip()
        hk = str(h.get("kind") or "")
        role = row.get("reference_role") or reference_role_text(hk, str(label))
        detail = notes[:140] + ("…" if len(notes) > 140 else "") if notes else ""
        voice_bit = (
            f" Voice lock: {voice}."
            if h.get("kind") == "character" and voice
            else ""
        )
        note_bit = f" Notes: {detail}." if detail else ""
        lines.append(
            f"<Picture {pic_i}> belongs ONLY to {label} ({call}): {role}.{note_bit}{voice_bit}"
        )
    for h in hits:
        label = h.get("name") or h.get("trigger") or "ref"
        notes = (h.get("notes") or "").strip()
        voice = (h.get("voice") or "").strip()
        hk = str(h.get("kind") or "")
        has_img = any(
            (row.get("asset") or {}).get("id") == h.get("id")
            or (
                not row.get("asset")
                and row.get("file")
                in {im.get("file") for im in (h.get("images") or []) if isinstance(im, dict)}
            )
            for row in image_rows
        )
        if has_img:
            continue
        note_bit = f" Description: {notes}." if notes else ""
        voice_bit = ""
        if hk == "character" and voice:
            voice_bit = (
                f" SPEAKER LOCK: {label} always speaks with this identical voice — {voice}."
            )
        if hk == "location":
            if notes:
                lines.append(
                    f"{label}: set-design guide —{note_bit} "
                    "Same place atmosphere every shot (materials, light, weather, mood); "
                    "camera and framing may change; do not clone a single still."
                )
            continue
        if hk == "creature":
            if notes:
                lines.append(
                    f"{label}:{note_bit} Same creature every shot; do not recast species."
                )
            continue
        if voice_bit or notes:
            lines.append(f"{label}:{note_bit}{voice_bit} Same person every shot; do not recast.")
    preamble = "\n".join(lines)
    prompt = scrub_llm_control_tags(prompt)
    if not preamble:
        return prompt
    if preamble[:40] in prompt:
        return prompt
    header = (
        "REFERENCE ASSETS (identity / set bible — NOT the filmed frame; "
        "multi-panel sheets must never appear as collage panels in the video):\n"
    )
    footer = (
        "\n\nACTION / SCENE TO FILM (invent cinematic framing from this text; "
        "use Pictures only to lock identity / wardrobe / creature / place):\n"
    )
    return scrub_llm_control_tags(f"{header}{preamble}{footer}{prompt}".strip())



def cast_voice_bible(lib: Optional[dict[str, Any]] = None) -> str:
    lib = lib or load()
    lines: list[str] = []
    for raw in lib.get("characters") or []:
        item = _clean_asset(raw, "character")
        name = (item.get("name") or "").strip()
        voice = (item.get("voice") or "").strip()
        if name and voice:
            lines.append(
                f"- {name}: identical speaking voice in every shot — {voice}. Never recast."
            )
    if not lines:
        return ""
    return (
        "CAST VOICE BIBLE — named speakers keep the same voice across the whole film; "
        "do not invent a new timbre between clips:\n" + "\n".join(lines)
    )


def film_audio_preamble(
    audio: Optional[dict[str, Any]] = None,
    *,
    allow_dialogue: bool = True,
) -> str:
    """Audio hint for cinema produce. Never plant example <d>…</d> text — H3 speaks it."""
    audio = _clean_audio(audio or {})
    if audio.get("mode") == "silent":
        return ""
    if not allow_dialogue:
        return (
            "No spoken dialogue. Diegetic ambience and SFX only. No music."
        )
    lang = audio.get("voice_lang") or "English"
    return (
        f"If and only if a shot already contains a <d>[{lang}] …</d> tag, "
        "speak that exact line with lipsync. "
        "Do not invent extra dialogue, narration, or voiceover. "
        "Do not read on-screen text aloud unless it is inside a <d> tag. "
        "The same named person must sound identical in every shot. "
        "No background music and no original score — underscore is mixed later."
    )


def prompts_have_dialogue(texts: list[str]) -> bool:
    """True if any shot text already requests spoken dialogue."""
    for raw in texts or []:
        t = str(raw or "")
        if re.search(r"<d\b", t, re.I):
            return True
        if re.search(r"\[[A-Za-z]+\]\s+\S+", t) and re.search(
            r"\b(says?|shouts?|whispers?|speaks?|dialogue|lipsync)\b", t, re.I
        ):
            return True
    return False


def bind_prompt(
    text: str,
    *,
    existing_refs: Optional[list[str]] = None,
    lora_id: str = "",
    lib: Optional[dict[str, Any]] = None,
    shot: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    if shot is not None and "bindings" in shot:
        bound = film_project.resolve(shot, lib or load(), ref_file_exists)
        lines = []
        for i, row in enumerate(bound["rows"], 1):
            a = row["asset"]
            role = row.get("reference_role") or reference_role_text(
                str(a.get("kind") or ""), str(a.get("name") or "")
            )
            notes = (a.get("notes") or "").strip()
            note_bit = f" {notes}" if notes else ""
            lines.append(f"<Picture {i}> belongs ONLY to {a.get('name')}: {role}{note_bit}")
        header = (
            "REFERENCE ASSETS (identity / set bible — NOT the filmed frame; "
            "multi-panel sheets must never appear as collage panels in the video):\n"
        )
        bound["prompt"] = scrub_llm_control_tags(
            header + "\n".join(lines) + "\n\nACTION / SCENE TO FILM:\n" + text
        )
        bound["prompt"] += (
            "\nKeep each referenced entity separate. Never transfer faces, clothing, anatomy or textures between entities. "
            "Called assets are characterization references; continue shots also keep prior-frame continuity for the scene."
        )
        bound["lora_id"] = lora_id
        return bound
    hits = match_prompt(text, lib)
    refs = [str(x) for x in (existing_refs or []) if x]
    bound_rows: list[dict[str, Any]] = []
    for h in hits:
        for im in mentioned_images(text, h):
            file = str(im.get("file") or "").strip()
            if not file:
                continue
            bound_rows.append({**im, "asset": h})
            if file not in refs:
                refs.append(file)
    refs = refs[:9]
    bound_rows = bound_rows[:9]
    chosen_lora = (lora_id or "").strip()
    chosen_strength = None
    if not chosen_lora:
        for h in hits:
            if h.get("kind") == "character" and h.get("lora_id"):
                chosen_lora = str(h["lora_id"])
                chosen_strength = h.get("lora_strength")
                break
    return {
        "prompt": scrub_llm_control_tags(
            annotate_prompt(text, hits, bound_rows) if hits else (text or "").strip()
        ),
        "ref_images": refs,
        "hits": hits,
        "lora_id": chosen_lora,
        "lora_strength": chosen_strength,
        "has_character": any(h.get("kind") == "character" for h in hits),
        "has_location": any(h.get("kind") == "location" for h in hits),
        "has_creature": any(h.get("kind") == "creature" for h in hits),
    }


def setup_preamble(setup: Optional[dict[str, Any]] = None) -> str:
    setup = _clean_setup(setup or {})
    parts: list[str] = []
    for key in ("look", "camera", "palette", "lighting", "era", "style", "purpose"):
        val = setup.get(key) or "auto"
        if val in ("", "auto"):
            continue
        hint = (SETUP_HINTS.get(key) or {}).get(val) or ""
        if hint:
            parts.append(hint)
    blob = " ".join(parts).strip()
    if not blob:
        return ""
    return "Visual production lock: " + blob


def apply_look(text: str, look: str) -> str:
    look = (look or "").strip()
    text = (text or "").strip()
    if not look:
        return text
    if look[:48] in text:
        return text
    return f"{look}\n\n{text}".strip()


_SEAMLESS_AUDIO_MARK = "AUDIO CONTINUITY (seamless chain)"
_SEAMLESS_AUDIO_ESTABLISH = "AUDIO BED (seamless take)"


def _extract_soundscape_hint(text: str) -> str:
    """Pull an existing soundscape / diegetic line from shot 1 if the user wrote one."""
    t = text or ""
    for pat in (
        r"(?im)^(?:diegetic\s+)?(?:soundscape|ambience|environment(?:al)?\s+sound)\s*[:\-]\s*(.+)$",
        r"(?im)^audio\s*(?:bed|track)?\s*[:\-]\s*(.+)$",
    ):
        m = re.search(pat, t)
        if m:
            return m.group(1).strip()[:240]
    return ""


def apply_seamless_audio_continuity(
    texts: list[str],
    *,
    silent: bool = False,
) -> list[str]:
    """H3MultishotSampler re-generates audio per shot then welds — without a shared
    bed in the script, ambience/SFX restart every --- block. Lock the diegetic bed.
    """
    out: list[str] = []
    cleaned = [(t or "").strip() for t in (texts or []) if str(t or "").strip()]
    if not cleaned:
        return []
    if silent:
        return cleaned
    bed = _extract_soundscape_hint(cleaned[0])
    if not bed:
        bed = "one continuous diegetic ambience motivated by this scene only"
    for i, text in enumerate(cleaned):
        if _SEAMLESS_AUDIO_MARK in text or _SEAMLESS_AUDIO_ESTABLISH in text:
            out.append(text)
            continue
        if i == 0:
            lock = (
                f"{_SEAMLESS_AUDIO_ESTABLISH}: establish this bed once and keep it "
                f"through the entire take — {bed}. "
                "No music, no BGM, no score, no phonk/techno/orchestral bed. "
                "Later shots must continue this same bed without restarting."
            )
        else:
            lock = (
                f"{_SEAMLESS_AUDIO_MARK}: continue the exact same diegetic ambience "
                f"and SFX bed from the previous shot without restarting — {bed}. "
                "Do not invent a new soundtrack, new music, or a different room tone. "
                "No BGM / no score. Audio should feel like one uninterrupted take."
            )
        out.append(f"{text}\n\n{lock}".strip())
    return out


def character_ids_in_text(text: str, lib: Optional[dict[str, Any]] = None) -> set[str]:
    """Cinema character asset ids mentioned in shot text (name / trigger / still name)."""
    out: set[str] = set()
    for h in match_prompt(text or "", lib):
        if h.get("kind") != "character":
            continue
        uid = str(h.get("id") or h.get("name") or "").strip()
        if uid:
            out.add(uid)
    return out


def character_ids_in_shot(shot: Optional[dict[str, Any]], lib: Optional[dict[str, Any]] = None) -> set[str]:
    """Identity ids for cast continuity: prefer explicit bindings over name matching."""
    lib = lib or load()
    if isinstance(shot, dict) and "bindings" in shot:
        chars = {
            str(a.get("id")): a
            for a in (lib.get("characters") or [])
            if isinstance(a, dict) and a.get("id")
        }
        out: set[str] = set()
        for binding in shot.get("bindings") or []:
            if not isinstance(binding, dict):
                continue
            aid = str(binding.get("asset_id") or "")
            asset = chars.get(aid)
            if asset:
                out.add(str(asset.get("identity_id") or asset.get("id")))
                continue
            snap = binding.get("snapshot")
            if isinstance(snap, dict) and str(snap.get("kind") or "character") == "character":
                out.add(str(snap.get("identity_id") or snap.get("id") or ""))
        return {x for x in out if x}
    return character_ids_in_text(str((shot or {}).get("text") or (shot or {}).get("h3Prompt") or ""), lib)


def apply_reentry_modes(
    shots: list[dict[str, Any]],
    lib: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Hard-cut (t2v) when a shot has no character continuity with the previous shot.

    Same beat / same cast overlap → keep continue. Cutaway or different cast with
    no overlap → t2v so last-frame drift does not steal character identity.
    Explicit bindings win over prompt name matching so unselected names cannot steer continuity.
    """
    lib = lib or load()
    out: list[dict[str, Any]] = []
    prev: set[str] = set()
    for i, raw in enumerate(shots or []):
        if not isinstance(raw, dict):
            continue
        shot = dict(raw)
        curr = character_ids_in_shot(shot, lib)
        mode = str(shot.get("mode") or ("t2v" if i == 0 else "continue")).lower()
        if mode in ("devam", "i2v", "last_frame"):
            mode = "continue"
        if i == 0:
            mode = "t2v"
        elif curr and not (curr & prev):
            mode = "t2v"
        shot["mode"] = mode
        out.append(shot)
        prev = curr
    return film_project.continuity(out)


def normalize_produce_shots(
    raw_shots: Any = None,
    script: str = "",
    modes: Optional[list[str]] = None,
) -> list[dict[str, Any]]:
    """Return [{text, mode}] ready to queue. Empty texts are dropped."""
    items: list[Any] = list(raw_shots) if isinstance(raw_shots, list) else []
    parsed: list[dict[str, Any]] = []
    mode_list = [str(m or "").strip().lower() for m in (modes or [])]
    if items:
        all_strings = all(isinstance(x, str) for x in items)
        for i, item in enumerate(items):
            if isinstance(item, dict):
                shot = _clean_shot(item, i)
            else:
                fallback = "t2v" if i == 0 else "continue"
                if i < len(mode_list):
                    fallback = mode_list[i]
                elif not all_strings:
                    fallback = "t2v"
                shot = _clean_shot({"text": str(item or ""), "mode": fallback}, i)
            if shot.get("text"):
                parsed.append(shot)
        return parsed
    texts = split_shots(script or "")
    return [
        _clean_shot({"text": t, "mode": "t2v" if i == 0 else "continue"}, i)
        for i, t in enumerate(texts)
    ]


def _merge_named_assets(kind: str, existing: list[dict[str, Any]], incoming: list[Any]) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for raw in existing:
        item = _clean_asset(raw, kind)
        key = (item.get("name") or item.get("id") or "").strip().lower()
        if not key:
            key = item["id"]
        by_key[key] = item
        order.append(key)
    for raw in incoming or []:
        if isinstance(raw, str):
            raw = {"name": raw}
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()
        if not name:
            continue
        key = name.lower()
        prev = by_key.get(key) or {}
        merged = {
            **prev,
            "name": name,
            "notes": str(raw.get("notes") or raw.get("description") or raw.get("card") or prev.get("notes") or ""),
            "voice": str(raw.get("voice") or prev.get("voice") or ""),
            "images": prev.get("images") or [],
            "image": prev.get("image") or "",
            "id": prev.get("id") or str(uuid.uuid4()),
        }
        if kind == "character":
            merged["lora_id"] = prev.get("lora_id") or ""
            merged["lora_strength"] = prev.get("lora_strength") or 0.8
        by_key[key] = _clean_asset(merged, kind)
        if key not in order:
            order.append(key)
    return [by_key[k] for k in order if k in by_key]


def _portrait_file(value: Any) -> str:
    file = str(value or "").strip()
    if not file or file.startswith("preview:"):
        return ""
    return file


def character_portrait_files(asset: Any) -> list[str]:
    """Uploaded character still filenames (not location plates, not blob previews)."""
    if not isinstance(asset, dict):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for im in asset.get("images") or []:
        file = ""
        if isinstance(im, dict):
            file = _portrait_file(im.get("file") or im.get("image"))
        elif isinstance(im, str):
            file = _portrait_file(im)
        if file and file not in seen:
            seen.add(file)
            out.append(file)
    leftover = _portrait_file(asset.get("image"))
    if leftover and leftover not in seen:
        out.append(leftover)
    return out


def bound_character_portraits(text: str, lib: Optional[dict[str, Any]] = None) -> list[str]:
    """Portrait files for character cards actually named in this prompt."""
    files: list[str] = []
    seen: set[str] = set()
    for hit in match_prompt(text, lib):
        if hit.get("kind") != "character":
            continue
        for file in character_portrait_files(hit):
            if file not in seen:
                seen.add(file)
                files.append(file)
    return files


def characters_missing_stills(lib: Optional[dict[str, Any]] = None) -> list[str]:
    """Character names with no uploaded stills (face lock weaker without them)."""
    lib = lib or load()
    missing: list[str] = []
    for ch in lib.get("characters") or []:
        if not isinstance(ch, dict):
            continue
        name = str(ch.get("name") or "").strip()
        if not name:
            continue
        if not character_portrait_files(ch):
            missing.append(name)
    return missing


def _clean_film_plan(raw: Any) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    try:
        total_sec = max(1, int(src.get("total_sec") or 60))
    except (TypeError, ValueError):
        total_sec = 60
    try:
        clip_sec = int(src.get("clip_sec") or 5)
    except (TypeError, ValueError):
        clip_sec = 5
    if clip_sec not in (4, 5, 6, 8, 10, 15):
        clip_sec = 5
    try:
        segment_size = max(1, min(8, int(src.get("segment_size") or 6)))
    except (TypeError, ValueError):
        segment_size = 6
    segments = src.get("segments") if isinstance(src.get("segments"), list) else []
    clean_segments: list[list[dict[str, Any]]] = []
    for seg in segments:
        if not isinstance(seg, list):
            continue
        row = [_clean_shot(s, i) for i, s in enumerate(seg) if isinstance(s, dict)]
        row = [s for s in row if s.get("text")]
        if row:
            clean_segments.append(row)
    try:
        current = max(0, int(src.get("current_segment") or 0))
    except (TypeError, ValueError):
        current = 0
    status = str(src.get("status") or "idle").strip().lower() or "idle"
    if status not in ("idle", "producing", "done", "concat"):
        status = "idle"
    return {
        "total_sec": total_sec,
        "clip_sec": clip_sec,
        "segment_size": segment_size,
        "shot_count": int(src.get("shot_count") or sum(len(s) for s in clean_segments)),
        "segment_count": len(clean_segments),
        "segments": clean_segments,
        "current_segment": current,
        "segment_batches": [str(x) for x in (src.get("segment_batches") or []) if str(x).strip()],
        "segment_job_ids": [
            [str(j) for j in row if str(j).strip()]
            for row in (src.get("segment_job_ids") or [])
            if isinstance(row, list)
        ],
        "auto_concat": bool(src.get("auto_concat", True)),
        "concat_done": bool(src.get("concat_done")),
        "final_batch_id": str(src.get("final_batch_id") or "").strip(),
        "status": status,
    }


def split_film_segments(
    shots: list[dict[str, Any]], segment_size: int = 6
) -> list[list[dict[str, Any]]]:
    size = max(1, min(8, int(segment_size or 6)))
    rows = [_clean_shot(s, i) for i, s in enumerate(shots or []) if isinstance(s, dict)]
    rows = [s for s in rows if s.get("text")]
    if not rows:
        return []
    out: list[list[dict[str, Any]]] = []
    for i in range(0, len(rows), size):
        out.append(rows[i : i + size])
    return out


def build_film_plan(
    shots: list[dict[str, Any]],
    *,
    total_sec: int = 60,
    clip_sec: int = 10,
    segment_size: int = 6,
    auto_concat: bool = True,
) -> dict[str, Any]:
    segments = split_film_segments(shots, segment_size)
    return _clean_film_plan(
        {
            "total_sec": total_sec,
            "clip_sec": clip_sec,
            "segment_size": segment_size,
            "shot_count": sum(len(s) for s in segments),
            "segment_count": len(segments),
            "segments": segments,
            "current_segment": 0,
            "segment_batches": [],
            "segment_job_ids": [],
            "auto_concat": auto_concat,
            "concat_done": False,
            "final_batch_id": "",
            "status": "idle",
        }
    )


def ingest_from_director_brief(brief: dict[str, Any], role_script: str = "") -> dict[str, Any]:
    """Director FilmBrief → cinema characters / locations / shots (keep stills)."""
    chars: list[dict[str, Any]] = []
    for c in brief.get("characters") or []:
        if isinstance(c, dict):
            chars.append(
                {
                    "name": c.get("name") or c.get("role") or "",
                    "notes": c.get("notes") or c.get("card") or c.get("description") or "",
                    "voice": c.get("voice") or "",
                }
            )
        elif str(c).strip():
            chars.append({"name": str(c).strip(), "notes": "", "voice": ""})
    locs: list[dict[str, Any]] = []
    for loc in brief.get("locations") or []:
        if isinstance(loc, dict):
            locs.append(
                {
                    "name": loc.get("name") or "",
                    "notes": loc.get("notes") or loc.get("card") or loc.get("description") or "",
                }
            )
        elif str(loc).strip():
            locs.append({"name": str(loc).strip(), "notes": ""})
    shots: list[dict[str, Any]] = []
    for i, s in enumerate(brief.get("shots") or []):
        if isinstance(s, dict):
            text = str(
                s.get("h3Prompt") or s.get("text") or s.get("prompt") or s.get("action") or ""
            ).strip()
            link = str(s.get("linkToPrev") or "")
            mode = "t2v" if i == 0 or link == "standalone" else "continue"
        else:
            text = str(s).strip()
            mode = "t2v" if i == 0 else "continue"
        if text:
            shots.append({"text": text, "mode": mode})
    parsed = {
        "title": str(brief.get("title") or brief.get("logline") or "").strip(),
        "characters": chars,
        "locations": locs,
        "shots": shots,
    }
    return apply_ingest(parsed, role_script or str(brief.get("logline") or ""))


def apply_ingest(parsed: dict[str, Any], role_script: str) -> dict[str, Any]:
    """Merge LLM-parsed role text into the cinema library (keep existing stills)."""
    data = load()
    title = str(parsed.get("title") or parsed.get("logline") or data.get("title") or "").strip()
    chars = parsed.get("characters") or []
    locs = parsed.get("locations") or []
    shots_raw = parsed.get("shots") or []
    shots = normalize_produce_shots(shots_raw, "")
    if not shots:
        shots = normalize_produce_shots(None, role_script)
    data["title"] = title or data.get("title") or ""
    data["role_script"] = role_script
    data["characters"] = _merge_named_assets("character", data.get("characters") or [], chars)
    data["locations"] = _merge_named_assets("location", data.get("locations") or [], locs)
    data["shots"] = shots
    return save(data)


def _archive_film(out: dict[str, Any]) -> None:
    fid = str(out.get("film_id") or "").strip()
    if not fid:
        return
    FILMS_DIR.mkdir(parents=True, exist_ok=True)
    (FILMS_DIR / f"{fid}.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def list_films() -> list[dict[str, Any]]:
    active = load()
    aid = str(active.get("film_id") or "")
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    FILMS_DIR.mkdir(parents=True, exist_ok=True)
    files = list(FILMS_DIR.glob("*.json"))
    if aid and not (FILMS_DIR / f"{aid}.json").is_file():
        _archive_film(active)
        files = list(FILMS_DIR.glob("*.json"))
    for p in files:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        fid = str(data.get("film_id") or p.stem)
        if fid in seen:
            continue
        seen.add(fid)
        rows.append(
            {
                "id": fid,
                "title": str(data.get("title") or "") or fid,
                "updated_at": data.get("updated_at") or 0,
                "active": fid == aid,
                "shots": len(data.get("shots") or []),
                "characters": len(data.get("characters") or []),
                "locations": len(data.get("locations") or []),
            }
        )
    if aid and aid not in seen:
        rows.append(
            {
                "id": aid,
                "title": str(active.get("title") or "") or aid,
                "updated_at": active.get("updated_at") or 0,
                "active": True,
                "shots": len(active.get("shots") or []),
                "characters": len(active.get("characters") or []),
                "locations": len(active.get("locations") or []),
            }
        )
    rows.sort(key=lambda x: float(x.get("updated_at") or 0), reverse=True)
    return rows


def new_film() -> dict[str, Any]:
    """Archive the current film, then open a blank project with a new id."""
    save(load())
    blank = json.loads(json.dumps(_EMPTY))
    blank["film_id"] = uuid.uuid4().hex[:10]
    return save(blank)


def switch_film(film_id: str) -> dict[str, Any]:
    fid = (film_id or "").strip()
    if not fid:
        raise ValueError("film yok")
    save(load())
    path = FILMS_DIR / f"{fid}.json"
    if not path.is_file():
        raise FileNotFoundError("film bulunamadı")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("film bozuk")
    data["film_id"] = fid
    CINEMA_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return load()


def _write_active_film(data: dict[str, Any]) -> dict[str, Any]:
    """Replace cinema.json without re-archiving a just-deleted film id."""
    fid = str(data.get("film_id") or "").strip() or uuid.uuid4().hex[:10]
    data = dict(data)
    data["film_id"] = fid
    data["updated_at"] = _now()
    CINEMA_FILE.parent.mkdir(parents=True, exist_ok=True)
    CINEMA_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    _archive_film(data)
    return load()


def delete_film(film_id: str) -> dict[str, Any]:
    """Delete a saved film. Works even when it is the active selection.

    Important: do NOT call new_film() after unlink — new_film() starts with
    save(load()) which would re-write films/<deleted_id>.json and resurrect it.
    """
    fid = (film_id or "").strip()
    if not fid:
        raise ValueError("film yok")
    active = load()
    path = FILMS_DIR / f"{fid}.json"
    if path.is_file():
        path.unlink()
    was_active = str(active.get("film_id") or "") == fid
    if not was_active:
        return active

    FILMS_DIR.mkdir(parents=True, exist_ok=True)
    others = [p for p in FILMS_DIR.glob("*.json") if p.stem != fid]
    if others:
        others.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        try:
            data = json.loads(others[0].read_text(encoding="utf-8"))
        except Exception:
            data = None
        if isinstance(data, dict):
            data["film_id"] = others[0].stem
            CINEMA_FILE.write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            return load()

    blank = json.loads(json.dumps(_EMPTY))
    blank["film_id"] = uuid.uuid4().hex[:10]
    blank["title"] = ""
    return _write_active_film(blank)


def shot_calls(text: str, lib: Optional[dict[str, Any]] = None) -> list[str]:
    bound = bind_prompt(text or "", lib=lib)
    names: list[str] = []
    seen: set[str] = set()
    for h in bound.get("hits") or []:
        for im in mentioned_images(text or "", h):
            n = str(im.get("name") or "").strip()
            if n and n not in seen:
                seen.add(n)
                names.append(n)
        label = str(h.get("name") or "").strip()
        if label and label not in seen:
            seen.add(label)
            names.append(label)
    return names


def produce_preview(lib: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    lib = lib or load()
    audio = _clean_audio(lib.get("audio"))
    silent = audio.get("mode") == "silent"
    look = setup_preamble(lib.get("setup") or {})
    head = "\n\n".join(
        x
        for x in (
            look,
            "" if silent else film_audio_preamble(audio),
            "" if silent else cast_voice_bible(lib),
        )
        if x
    )
    shots = []
    has_stills = False
    for s in lib.get("shots") or []:
        if not isinstance(s, dict) or not (s.get("text") or "").strip():
            continue
        text = apply_look(s["text"], head)
        bound = bind_prompt(text, lib=lib, shot=s)
        refs = bound.get("ref_images") or []
        if refs:
            has_stills = True
        shots.append(
            {
                "id": s.get("id"),
                "mode": s.get("mode") or "t2v",
                "calls": shot_calls(s.get("text") or "", lib),
                "refs": len(refs),
                "prompt": bound.get("prompt") or text,
                "errors": bound.get("errors") or [],
            }
        )
    return {
        "look": look,
        "head": head,
        "silent": silent,
        "has_stills": has_stills,
        "shots": shots,
    }


def _ref_files_in(lib: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for key in ("characters", "locations", "creatures"):
        for raw in lib.get(key) or []:
            item = raw if isinstance(raw, dict) else {}
            for im in item.get("images") or []:
                if isinstance(im, dict) and im.get("file"):
                    names.append(str(im["file"]))
                elif isinstance(im, str) and im.strip():
                    names.append(im.strip())
            if item.get("image"):
                names.append(str(item["image"]))
    for shot in lib.get("shots") or []:
        if shot.get("first_frame_name"): names.append(shot["first_frame_name"])
        for binding in shot.get("bindings") or []:
            snapshot = binding.get("snapshot") or {}
            for a in (snapshot, snapshot.get("identity_reference") or {}):
                names.extend(str(im.get("file")) for im in a.get("images", []) if im.get("file"))
    out: list[str] = []
    seen: set[str] = set()
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def export_zip() -> bytes:
    lib = load()
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("cinema.json", json.dumps(lib, indent=2, ensure_ascii=False))
        for name in _ref_files_in(lib):
            src = REFS_DIR / Path(name).name
            if src.is_file():
                zf.write(src, f"refs/{src.name}")
        score = str((_clean_audio(lib.get("audio"))).get("score_id") or "").strip()
        if score:
            for p in MUSIC_DIR.glob(f"{score}*"):
                if p.is_file() and p.suffix.lower() != ".json":
                    zf.write(p, f"music/{p.name}")
                    break
    return buf.getvalue()


def import_zip(raw: bytes) -> dict[str, Any]:
    save(load())
    buf = BytesIO(raw)
    with zipfile.ZipFile(buf, "r") as zf:
        names = zf.namelist()
        cine_name = next((n for n in names if n.endswith("cinema.json")), None)
        if not cine_name:
            raise ValueError("zip içinde cinema.json yok")
        data = json.loads(zf.read(cine_name).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("cinema.json bozuk")
        REFS_DIR.mkdir(parents=True, exist_ok=True)
        for n in names:
            if not n.startswith("refs/") or n.endswith("/"):
                continue
            dest = REFS_DIR / Path(n).name
            with zf.open(n) as src, dest.open("wb") as out:
                shutil.copyfileobj(src, out)
        MUSIC_DIR.mkdir(parents=True, exist_ok=True)
        for n in names:
            if not n.startswith("music/") or n.endswith("/"):
                continue
            dest = MUSIC_DIR / Path(n).name
            with zf.open(n) as src, dest.open("wb") as out:
                shutil.copyfileobj(src, out)
    data["film_id"] = uuid.uuid4().hex[:10]
    return save(data)


def _sheet_is_creature(name: str = "", notes: str = "") -> bool:
    """True when the card describes a non-human creature (dragon, beast, etc.)."""
    blob = f"{name} {notes}".lower()
    keys = (
        "dragon",
        "ejderha",
        "ejder",
        "wyvern",
        "drake",
        "creature",
        "yaratık",
        "yaratik",
        "beast",
        "canavar",
        "monster",
        "griffin",
        "griffon",
        "phoenix",
        "ankylosaur",
        "dinosaur",
        "dinozor",
        "wolf",
        "kurt",
        "lion",
        "aslan",
        "tiger",
        "kaplan",
        "serpent",
        "yılan",
        "snake",
        "bird",
        "kuş",
        "kus",
        "robot",
        "mecha",
        "golem",
        "demon",
        "iblis",
        "alien",
        "uzaylı",
        "uzayli",
        "kaiju",
        "godzilla",
        "hydra",
        "centaur",
        "minotaur",
        "full body animal",
        "non-human",
        "nonhuman",
        "quadruped",
        "four-legged",
        "dört ayaklı",
        "dortayakli",
        "scales",
        "pullu",
        "wings and claws",
        "kanatlı",
        "kanatli",
    )
    if any(k in blob for k in keys):
        # Cosplay / mask on a human should stay human sheet
        human_override = (
            "mask wearing",
            "wearing a mask",
            "cosplay",
            "human in",
            "man wearing",
            "woman wearing",
            "person wearing",
            "insan kostüm",
            "maskeli insan",
        )
        if any(h in blob for h in human_override):
            return False
        return True
    return False


def build_character_sheet_prompt(
    name: str,
    notes: str = "",
    *,
    style_line: str = "",
    has_face_ref: bool = False,
    force_creature: bool = False,
) -> str:
    """H3 SCENE prompt for a 3-panel character turnaround still (portrait|front|back)."""
    who = (name or "character").strip() or "character"
    look = (notes or "").strip()
    creature = bool(force_creature) or _sheet_is_creature(who, look)
    if not look:
        look = (
            "legendary dragon: massive scaled body, four legs, membranous wings, long tail, "
            "horned reptilian head, no human anatomy"
            if creature
            else "distinctive face, clear age, hair, wardrobe, and proportions"
        )
    style = (style_line or "").strip() or (
        "cinematic fantasy creature photography, detailed scales and anatomy"
        if creature
        else "photorealistic live-action cinematography, natural skin texture"
    )
    identity = ""
    if has_face_ref:
        if creature:
            identity = (
                "IDENTITY LOCK: <Picture 1> is the creature / species reference. "
                "All three panels must show the same non-human creature as Picture 1 — "
                "identical head shape, scales/fur, colors, and proportions. "
                "Do not turn it into a human wearing a costume or mask. "
            )
        else:
            identity = (
                "IDENTITY LOCK: <Picture 1> is the face / identity reference for this character. "
                "All three panels must show the same person as Picture 1 — identical face shape, "
                "eyes, nose, mouth, age, skin tone, and hair. Do not invent a different face. "
            )
    if creature:
        return (
            f"Locked static CREATURE reference sheet for {who}. "
            f"{identity}"
            "CRITICAL: the subject is a full non-human creature (animal / mythical beast), "
            "NOT a human, NOT a person in a dragon mask, NOT cosplay, NOT a bipedal humanoid "
            "wearing a costume. Show the real creature body. "
            "One continuous shot, no cuts, camera completely locked, no pan, no zoom, no dialogue, silent. "
            "A single wide photographic frame divided into three equal vertical panels side by side "
            "on a seamless medium-grey studio backdrop with soft even studio lighting, no text, no logos, no watermark. "
            "Left panel: close-up of the creature HEAD only (snout/jaws/eyes/horns), facing camera, sharp scale detail. "
            "Center panel: full-body FRONT or three-quarter standing pose of the entire creature, "
            "head-to-tail / wings visible, four legs or true creature anatomy, grounded on studio floor. "
            "Right panel: full-body REAR or opposite three-quarter of the same creature, identical species and markings. "
            "All three panels show the exact same creature with consistent anatomy, color, and scale pattern. "
            f"Creature appearance: {look}. "
            f"Visual craft: {style}. "
            "Clean production reference plate, not a story scene, empty grey studio, no human figures."
        )
    return (
        f"Locked static character reference sheet for {who}. "
        f"{identity}"
        "One continuous shot, no cuts, camera completely locked, no pan, no zoom, no dialogue, silent. "
        "A single wide photographic frame divided into three equal vertical panels side by side "
        "on a seamless medium-grey studio backdrop with soft even studio lighting, no text, no logos, no watermark. "
        "Left panel: close-up head-and-shoulders portrait facing camera, neutral expression, sharp facial detail. "
        "Center panel: full-body front standing pose, arms relaxed at sides, head-to-toe visible, same identity and wardrobe. "
        "Right panel: full-body back view, identical stance and clothing, same hair and proportions. "
        "All three panels show the exact same person with consistent face, body, and outfit. "
        f"Subject appearance: {look}. "
        f"Visual craft: {style}. "
        "Clean production reference plate, not a story scene, no props clutter, bare studio floor."
    )


def build_location_sheet_prompt(
    name: str,
    notes: str = "",
    *,
    style_line: str = "",
    has_place_ref: bool = False,
) -> str:
    """H3 SCENE prompt for a single location reference still (one frame, no triptych)."""
    place = (name or "location").strip() or "location"
    look = (notes or "").strip() or (
        "clear architecture, lighting, materials, and spatial depth"
    )
    style = (style_line or "").strip() or (
        "photorealistic live-action cinematography, natural materials"
    )
    place_lock = ""
    if has_place_ref:
        place_lock = (
            "PLACE LOCK: <Picture 1> is the visual reference for this location. "
            "Match architecture, materials, lighting, and spatial layout of Picture 1 — "
            "same place, not a different set. "
        )
    return (
        f"Locked static location reference still for {place}. "
        f"{place_lock}"
        "One continuous shot, no cuts, camera completely locked, no dialogue, silent. "
        "ONE single wide cinematic photograph of the whole place — one cohesive frame only. "
        "Do NOT split into panels, triptych, grid, collage strips, or side-by-side views. "
        "No black bars, no panel dividers, no multi-angle montage. "
        "Show the full space in one establishing hero angle: architecture, depth, light, "
        "materials, and atmosphere readable at a glance. "
        f"Place description: {look}. "
        f"Visual craft: {style}. "
        "Clean production reference plate, empty of named characters unless required by the description."
    )
