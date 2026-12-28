"""Persisted Spectrum video blend; independent of solver step scheduling."""
import json
import math
import contextvars
from contextlib import contextmanager
from pathlib import Path

SETTINGS_PATH = Path(__file__).resolve().parents[1] / "data" / "h3_acceleration.json"
PRESETS = {"light": 0.25, "balanced": 0.5, "strong": 0.75}
LOW_VRAM_PROFILES = ("balanced", "low_vram", "minimum_vram", "maximum_speed", "custom")
FACTORY_SETTINGS = {
    "spectrum_enabled": True,
    "spectrum_preset": "balanced",
    "spectrum_blend_weight": 0.5,
    "sparse_enabled": True,
    "sage_enabled": True,
    "low_vram_enabled": False,
    "low_vram_profile": "low_vram",
    "low_vram_prefetch": "keep",
}
_render_settings = contextvars.ContextVar('h3_render_acceleration', default=None)


def _default_on(raw, key, *, when_missing=True):
    """Missing switch means on. An explicit false stays off.

    A non-object file (null, a broken read already replaced with {}) does not
    invent an on switch unless when_missing says so.
    """
    if key not in raw:
        return when_missing
    return raw.get(key) is True


@contextmanager
def render_settings(settings):
    """Per-render replay settings; never change the application's global controls."""
    token = _render_settings.set(clean_settings(settings))
    try:
        yield
    finally:
        _render_settings.reset(token)


def graph_settings(graph):
    """Recorded graph truth, independent of settings changed after submission."""
    inputs = next((node.get('inputs', {}) for node in graph.values()
                   if node.get('class_type') == 'SpectrumApplyMiniMaxH3'), None)
    if inputs is None:
        return {'enabled': False}
    return {'enabled': inputs.get('enabled') is True,
            'video_blend_weight': inputs.get('blend_weight'),
            'audio_blend_weight': inputs.get('audio_blend_weight'),
            'offline_smoothing_replay': inputs.get('offline_smoothing_replay')}


def sparse_graph_settings(graph):
    """Record the configured path without claiming a GPU kernel executed.

    With verbose enabled Core records sparse execution or dense fallback reasons
    in ComfyUI's log. Actual GPU acceptance is verified separately from this plan.
    """
    inputs = next((node.get('inputs', {}) for node in graph.values()
                   if node.get('class_type') == 'BlockSparseAttention'), None)
    if inputs is None:
        return {'configured': False, 'runtime_verified': False}
    return {'configured': True, 'method': inputs.get('selection'),
            'tau': inputs.get('selection.tau'), 'min_tokens': inputs.get('min_tokens'),
            'start_percent': inputs.get('start_percent'), 'end_percent': inputs.get('end_percent'),
            'sink_conditioning': inputs.get('sink_conditioning'),
            'diagnostics': bool(inputs.get('verbose')), 'runtime_verified': False}


def clean_settings(raw):
    trusted = isinstance(raw, dict)
    raw = raw if trusted else {}
    preset = raw.get("spectrum_preset", "balanced")
    preset = preset if preset in (*PRESETS, "custom") else "balanced"
    weight = raw.get("spectrum_blend_weight", PRESETS.get(preset, 0.5))
    try:
        if isinstance(weight, bool):
            raise ValueError
        weight = float(weight)
        if not math.isfinite(weight) or not 0 <= weight <= 1:
            raise ValueError
    except (TypeError, ValueError):
        weight = PRESETS.get(preset, 0.5)
    if preset in PRESETS and weight != PRESETS[preset]:
        preset = "custom"
    low_vram_profile = raw.get("low_vram_profile", "low_vram")
    if low_vram_profile not in LOW_VRAM_PROFILES:
        low_vram_profile = "low_vram"
    return {"spectrum_enabled": _default_on(raw, "spectrum_enabled", when_missing=trusted),
            "spectrum_preset": preset, "spectrum_blend_weight": weight,
            "sparse_enabled": _default_on(raw, "sparse_enabled", when_missing=trusted),
            # Missing means on: SageAttention ran automatically before it became switchable.
            "sage_enabled": raw.get("sage_enabled") is not False,
            # Driven by hardware setup (lowMemory), not a default accelerator.
            "low_vram_enabled": raw.get("low_vram_enabled") is True,
            "low_vram_profile": low_vram_profile,
            "low_vram_prefetch": "disable" if raw.get("low_vram_prefetch") == "disable" else "keep"}


def load_settings(path=None):
    if path is None and _render_settings.get() is not None:
        return dict(_render_settings.get())
    try:
        return clean_settings(json.loads((path or SETTINGS_PATH).read_text(encoding="utf-8")))
    except FileNotFoundError:
        # Fresh install: same accelerator stack as the working Studio profile.
        return clean_settings(FACTORY_SETTINGS)
    except (OSError, ValueError, TypeError):
        # A broken file is not a saved "on". A real {} file still defaults on.
        return clean_settings(None)


def update_settings(current, changes):
    merged = {**clean_settings(current), **changes}
    preset = changes.get("spectrum_preset")
    if "spectrum_blend_weight" in changes:
        merged["spectrum_preset"] = "custom"
    elif preset in PRESETS:
        merged["spectrum_blend_weight"] = PRESETS[preset]
    return clean_settings(merged)


def save_settings(settings, path=None):
    path = path or SETTINGS_PATH
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(clean_settings(settings), indent=2), encoding="utf-8")
    temporary.replace(path)
