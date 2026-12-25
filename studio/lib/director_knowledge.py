"""Short, versioned director rule fragments. Paths are never the payload."""
from __future__ import annotations

from typing import Any

SOURCE_VERSION = "h3-director-knowledge-2026-12-20"

FRAGMENTS: dict[str, dict[str, str]] = {
    "seconds": {
        "id": "seconds",
        "version": SOURCE_VERSION,
        "text": (
            "Cover every local second. A 5 s shot uses 0-1, 1-2, 2-3, 3-4, 4-5. "
            "The first start is 0 and the last end equals the clip duration. "
            "No gap, overlap, or empty second."
        ),
    },
    "coverage": {
        "id": "coverage",
        "version": SOURCE_VERSION,
        "text": (
            "Each shot names viewpoint, screen position, timed action, one motivated camera reaction, "
            "and an end frame. Vary height and side. Do not stay on a flat side-on profile. "
            "Keep an explicit camera preference."
        ),
    },
    "causality": {
        "id": "causality",
        "version": SOURCE_VERSION,
        "text": (
            "Order each action as trigger, movement, visible result, then reaction. "
            "A camera move needs a cause. An untriggered bell does not ring. "
            "A miss has no contact. A block stops the strike."
        ),
    },
    "physics": {
        "id": "physics",
        "version": SOURCE_VERSION,
        "text": (
            "Objects follow a path: the egg reaches the pan, the coffee reaches the cup. "
            "Do not swap destinations. Weight, contact, and leftover state carry forward."
        ),
    },
    "dialogue": {
        "id": "dialogue",
        "version": SOURCE_VERSION,
        "text": (
            "Keep the spoken language. A silent scene stays silent. "
            "Change an exact line only when the user asked to edit dialogue. "
            "Visual instructions may be English; quoted speech stays original."
        ),
    },
    "identity": {
        "id": "identity",
        "version": SOURCE_VERSION,
        "text": (
            "Use only identities that belong to this film and are visible in this shot. "
            "An empty visible list stays empty. A costume change does not change the face. "
            "Do not import another film's names."
        ),
    },
    "continuum": {
        "id": "continuum",
        "version": SOURCE_VERSION,
        "text": (
            "A new camera setup, location, or time is a cut. The same move continuing is a linked section. "
            "A requested single take must not invent cuts. Continue starts from the previous end frame "
            "and does not replay the action."
        ),
    },
    "camera": {
        "id": "camera",
        "version": SOURCE_VERSION,
        "text": (
            "A camera-only change keeps events, seconds, dialogue, costume, references, seed, and LoRA. "
            "Automatic angles prefer three-quarter or over-shoulder views, never a continuous flat profile."
        ),
    },
    "plan_json": {
        "id": "plan_json",
        "version": SOURCE_VERSION,
        "text": (
            "Return one JSON object with schema h3-director-plan-v1. "
            "Do not invent settings, reference ids, features, APIs, files, shell, or queue commands. "
            "No thinking text and no free-form commands."
        ),
    },
}

TASK_FRAGMENTS = {
    "to_h3": ("plan_json", "seconds", "coverage", "causality", "dialogue", "identity"),
    "cinematic": ("plan_json", "seconds", "coverage", "causality", "camera"),
    "movement": ("plan_json", "seconds", "causality", "physics"),
    "physics": ("plan_json", "physics", "causality", "seconds"),
    "camera": ("plan_json", "camera", "coverage", "continuum"),
    "dialogue": ("plan_json", "dialogue", "seconds"),
    "consistency": ("seconds", "identity", "dialogue", "continuum", "physics"),
    "alternative": ("plan_json", "seconds", "coverage", "causality", "dialogue", "identity"),
    "ops": ("plan_json", "camera", "continuum", "seconds"),
    "duration": ("continuum", "seconds", "dialogue"),
}


def compile_rules(task: str, *, module: str = "scene", budget: int = 1400) -> dict[str, Any]:
    keys = list(TASK_FRAGMENTS.get(task) or TASK_FRAGMENTS["to_h3"])
    if module == "director" and "continuum" not in keys:
        keys.append("continuum")
    chosen: list[dict[str, str]] = []
    used = 0
    for key in keys:
        frag = FRAGMENTS[key]
        text = frag["text"]
        if used + len(text) > budget and chosen:
            break
        chosen.append({"id": frag["id"], "version": frag["version"], "text": text})
        used += len(text)
    return {
        "source_version": SOURCE_VERSION,
        "task": task,
        "module": module,
        "rules": chosen,
        "rule_ids": [item["id"] for item in chosen],
        "chars": used,
    }


def rules_prompt(compiled: dict[str, Any]) -> str:
    lines = [f"Knowledge source {compiled.get('source_version')}."]
    for item in compiled.get("rules") or []:
        lines.append(f"- {item['id']}: {item['text']}")
    return "\n".join(lines)
