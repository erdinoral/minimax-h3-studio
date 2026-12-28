"""Thin ComfyUI HTTP client."""
from __future__ import annotations

import asyncio
import json
import os
import re
import struct
import subprocess
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

import httpx
from . import h3_acceleration

DEFAULT_MODELS = {
    "unet": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    "clip": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
    "vae": "minimax_h3_video_vae_fp16.safetensors",
    "audio_vae": "minimax_h3_audio_vae_fp32.safetensors",
}

REF2VA_MODELS = {
    **DEFAULT_MODELS,
    "unet": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
}


def enhance_ref_prompt(
    text: str,
    *,
    n_images: int,
    role: str = "general",
    n_face: int = 0,
) -> str:
    """Ensure <Picture N> tags exist; for face mode add identity-lock preamble."""
    prompt = (text or "").strip()
    if n_images <= 0:
        return prompt
    has_tags = any(f"<Picture {i}>" in prompt for i in range(1, n_images + 1))
    if role == "asset_new":
        # Older queued jobs may still contain the generic reference preamble.
        prompt = re.sub(
            r"^Use (?:<Picture \d+>\s*)+as visual reference\(s\) for style / subject / scene as described below\.\s*",
            "", prompt,
        )
        marker = "SCENE FROM FRAME ZERO:"
        if not prompt.startswith(marker):
            prompt = (
                marker + " At 0.00 seconds the video already shows the requested scene, "
                "opening composition, setting and action below. This is a new camera shot. "
                "The numbered pictures are appearance references for their assigned assets only. "
                "Use facial identity, hair, wardrobe, animal markings and environment materials; "
                "match each assigned face exactly, and do not replace it with a famous or generic version of the name. "
                "The scene description determines pose, blocking and camera framing. "
                "Do not display, animate or transition out of the reference photographs. "
                "No opening portrait, turntable, character sheet, studio backdrop, reference montage "
                "or dissolve into the scene.\n\n" + prompt
            )
    elif role == "asset_native":
        # Native latent continuation has no first-frame picture: every numbered
        # image is an identity reference that H3 may otherwise paste into frame.
        marker = "NATIVE CONTINUATION:"
        if not prompt.startswith(marker):
            pics = ", ".join(f"<Picture {i}>" for i in range(1, n_images + 1))
            prompt = (
                marker + " The video continues the previous clip's moving scene from its "
                "carried context; this is not a new establishing shot. "
                f"{pics} {'is an appearance reference' if n_images == 1 else 'are appearance references'} "
                "only, not filmed frames. Use each only for its assigned subject identity, wardrobe, "
                "vehicle geometry or environment materials. Never display, paste, enlarge, overlay "
                "or cut to a reference photograph: no floating heads, portrait inserts, studio "
                "backdrops, character sheets or reference montage. Each person appears exactly once, "
                "at the position and scale the scene describes.\n\n" + prompt
            )
    elif role in ("face_continue", "asset_continue"):
        # Picture 1 is the previous final frame, not a portrait. Portraits
        # follow only as identity references; never ask H3 to animate them.
        face_pics = ", ".join(f"<Picture {i}>" for i in range(2, n_images + 1))
        lock = (
            "<Picture 1> is the exact final frame of the previous clip and the "
            "opening frame of this clip at 0.00 seconds. Preserve its framing, "
            "camera, pose, costume, lighting and scene layout. Continue the "
            "action from this frame without restarting the scene."
        )
        if face_pics:
            identity_rule = (
                f" {face_pics} {'is' if n_images == 2 else 'are'} identity reference(s) only. "
                "Use their facial features for the matching named character already "
                "present in <Picture 1>; do not use their background, pose, framing "
                "or lighting. Never animate a portrait or turn it into the scene."
            )
            if role == "asset_continue":
                identity_rule = (
                    f" {face_pics} are the separately numbered asset references. "
                    "Use each for its assigned subject identity, vehicle geometry, entity appearance "
                    "or environment materials only. They are not opening frames. Do not copy their "
                    "camera angle, pose, studio background, panel layout or composition. "
                    "Never turn a reference sheet into a filmed poster or collage. "
                    "The opening composition and ongoing motion come from <Picture 1>."
                )
            lock += identity_rule
        prompt = f"{lock}\n\n{prompt}".strip()
    elif role == "face":
        pics = ", ".join(f"<Picture {i}>" for i in range(1, n_images + 1))
        lock = (
            f"{pics} {'is' if n_images == 1 else 'are'} the face / identity reference "
            f"for the main character. Lock this person's face, age, hair, eyes and skin "
            f"across the whole clip. Preserve identity — do not change who they are."
        )
        if not has_tags or "identity" not in prompt.lower():
            prompt = f"{lock}\n\n{prompt}".strip()
    elif not has_tags:
        tags = " ".join(f"<Picture {i}>" for i in range(1, n_images + 1))
        prompt = (
            f"Use {tags} as visual reference(s) for style / subject / scene as described below.\n\n"
            f"{prompt}"
        ).strip()
    return prompt


def _background_lock(tags: str, picture: int) -> str:
    return (
        f"Background lock: replace only the background with the environment shown in <Picture {picture}>. "
        f"Keep {tags}'s camera path, framing, shot cuts and timing. "
        "Match the new background to that camera movement in every frame. "
        f"Do not copy people, faces, clothing or foreground objects from <Picture {picture}>. "
        "Keep the people in front of the new background."
    )


def enhance_video_ref_prompt(
    text: str,
    *,
    n_videos: int,
    role: str = "motion",
    n_images: int = 0,
    face_target: str = "",
    swap_bindings: Optional[list] = None,
    background_picture: int = 0,
) -> str:
    """Give Ref2VA video inputs their required tags and a transform-first role.

    Ref2VA only associates a connected video with the requested role when the
    prompt explicitly names it as ``<Video N>``.  A plain "Video 1" sentence
    is easy for the model to treat as descriptive text, which makes a motion
    reference overwhelm the requested restyle.
    """
    prompt = (text or "").strip()
    if n_videos <= 0:
        return prompt
    tags = ", ".join(f"<Video {i}>" for i in range(1, n_videos + 1))
    has_tags = any(
        re.search(rf"<\s*video\s+{i}\s*>", prompt, flags=re.IGNORECASE)
        for i in range(1, n_videos + 1)
    )
    try:
        background_picture = int(background_picture or 0)
    except (TypeError, ValueError):
        background_picture = 0
    if background_picture < 1 or background_picture > n_images:
        background_picture = 0
    identity_pics = [i for i in range(1, n_images + 1) if i != background_picture]
    pics = ", ".join(f"<Picture {i}>" for i in identity_pics) or "the reference picture"
    bindings = [item for item in (swap_bindings or []) if isinstance(item, dict) and item.get("target_label")]
    multi = len(bindings) >= 2
    if background_picture:
        scene_lock = (
            f"Keep {tags}'s full motion, camera path, framing, shot cuts and timing. "
            f"Replace only the background with the environment shown in <Picture {background_picture}>. "
        )
        region_lock = (
            "The listed faces and the background are the edited regions. "
            if multi else
            "The selected face and the background are the edited regions. "
        )
    else:
        scene_lock = (
            "Preserve the source background and its full motion, camera path, framing, shot cuts "
            "and timing. "
        )
        region_lock = (
            "The listed faces are the only edited regions. "
            if multi else
            "The selected face is the sole edited region."
        )
    if role == "face_swap":
        if multi:
            mapped = " ".join(
                f"<Picture {i}> supplies facial identity only for the {bindings[i - 1]['target_label']}."
                for i in range(1, len(bindings) + 1)
            )
            lock = (
                f"Source timeline lock: preserve {tags} from its first frame through its last frame. "
                f"{mapped} "
                f"All composition, appearance outside the listed faces and motion come from {tags}. "
                "Track each listed source person through every angle and cut. "
                "Identify each listed person by that person's own face, hair and clothing, "
                "not by who stands on the left or right in the current shot. "
                "Match each source head pose, expression, mouth movement and lip timing. "
                "Keep each listed person's head facing the same direction as in the source. "
                "When a listed person's face is not visible, keep that source head unchanged, "
                "including the back of the head; do not turn the head toward the camera and "
                "do not draw a face onto the back of the head. "
                "Preserve the source hairstyle, hairline, body, clothing and objects covering the face. "
                "Preserve every unlisted person's identity and actions. "
                "Do not apply any listed identity to an unlisted person. "
                f"{scene_lock}Preserve the source audio and its synchronization. "
                "Match each replacement face to its source frame's lighting and shadows. "
                f"{region_lock}"
                "Leave every other face unchanged."
            )
        else:
            lock = (
                f"Source timeline lock: preserve {tags} from its first frame through its last frame. "
                f"Change only the selected person's facial identity to the face in {pics}. "
                f"{pics} supplies facial identity only. All composition, appearance outside the face "
                f"and motion come from {tags}. "
                "Track that same source person through every angle and cut. "
                "Identify the selected person by that person's own face, hair and clothing, "
                "not by who stands on the left or right in the current shot. "
                "Match the source head pose, expression, mouth movement and lip timing. "
                "Keep the selected person's head facing the same direction as in the source. "
                "When the selected person's face is not visible, keep the source head unchanged, "
                "including the back of the head; do not turn the head toward the camera and "
                "do not draw a face onto the back of the head. "
                "Preserve the source hairstyle, hairline, body, clothing and objects covering the face. "
                "Preserve every other person's identity and actions. "
                "Do not apply the reference identity to any other person. "
                f"{scene_lock}Preserve the source audio and its synchronization. "
                "Match the replacement face to each source frame's lighting and shadows. "
                f"{region_lock.rstrip()}"
            )
            target = " ".join(str(face_target or "").split())
            if target:
                lock += (
                    f" Face lock: change only the {target}. "
                    "Leave every other face unchanged. "
                    "The lock follows that same person when the shot reverses."
                )
        if "Source timeline lock:" in prompt:
            result = prompt
        else:
            fallback = (
                f"{lock}\n\nApply each listed Picture to its named person, matching "
                "the source head pose, expressions, mouth shapes and lip timing."
                if multi else
                f"{lock}\n\nApply the face identity in {pics} to the main person, matching "
                "the source head pose, expressions, mouth shapes and lip timing."
            )
            result = (f"{lock}\n\n{prompt}" if prompt else fallback).strip()
        if background_picture and "Background lock:" not in result:
            result = f"{_background_lock(tags, background_picture)}\n\n{result}".strip()
        return result
    if role == "swap":
        target = " ".join(str(face_target or "").split())
        lock = ""
        if multi and "Character lock:" not in prompt:
            mapped = " ".join(
                f"Change only the {item['target_label']} using <Picture {i}>."
                for i, item in enumerate(bindings, start=1)
            )
            lock = (
                f"Character lock: {mapped} "
                "Leave every other person and object unchanged.\n\n"
            )
        elif target and "Character lock:" not in prompt:
            lock = (
                f"Character lock: change only the {target}. "
                "Leave every other person and object unchanged.\n\n"
            )
        if "Source timeline lock:" in prompt:
            result = f"{lock}{prompt}".strip()
        else:
            if multi:
                appearance = (
                    "Replace only the listed people with their matching Picture references. "
                    "Each listed Picture supplies that character's face, hair, clothing and body only. "
                )
                scene = (
                    f"All camera, framing, pose, motion and timing come from {tags}. "
                    "Do not copy any Picture's camera or composition. "
                    if background_picture else
                    f"All scene, background, camera, framing, pose, motion and timing come from {tags}. "
                    "Do not copy any Picture's background, room, camera or composition. "
                )
                motion = "Match each listed source person's pose, gaze, expression and movement. "
            else:
                appearance = (
                    f"Replace the selected person in {tags} with the character in {pics}. "
                    f"{pics} supplies that character's face, hair, clothing and body only. "
                )
                scene = (
                    f"All camera, framing, pose, motion and timing come from {tags}. "
                    f"Do not copy {pics}'s camera or composition. "
                    if background_picture else
                    f"All scene, background, camera, framing, pose, motion and timing come from {tags}. "
                    f"Do not copy {pics}'s background, room, camera or composition. "
                )
                motion = "Match the source pose, gaze, expression and movement. "
            source_lock = (
                f"Source timeline lock: preserve {tags} from its first frame through its last frame. "
                f"{appearance}{scene}{motion}"
                "Preserve every other person and object. "
                "Preserve the source audio and its synchronization."
            )
            result = (f"{source_lock}\n\n{lock}{prompt}" if prompt else f"{source_lock}\n\n{lock}".strip()).strip()
        if background_picture and "Background lock:" not in result:
            result = f"{_background_lock(tags, background_picture)}\n\n{result}".strip()
        return result
    if has_tags:
        result = prompt
    else:
        result = (
            f"{tags} {'is' if n_videos == 1 else 'are'} motion, timing, choreography, "
            "and camera reference only. Keep their action and framing, but transform "
            "the subjects, appearance, style, and scene exactly as the prompt and "
            "<Picture N> references request; do not simply reproduce the source video.\n\n"
            f"{prompt}"
        ).strip()
    if background_picture and "Background lock:" not in result:
        result = f"{_background_lock(tags, background_picture)}\n\n{result}".strip()
    return result


class ComfyClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8188"):
        u = (base_url or "").strip() or "http://127.0.0.1:8188"
        if not u.startswith(("http://", "https://")):
            u = "http://" + u.lstrip("/")
        self.base_url = u.rstrip("/")
        self.client_id = str(uuid.uuid4())
        self._test_blocked = os.environ.get("H3_STUDIO_TEST") == "1"
        if self._test_blocked:
            from urllib.parse import urlparse
            parsed = urlparse(self.base_url)
            if parsed.hostname not in ("127.0.0.1", "localhost") or parsed.port in (None, 8188, 42003, 42000):
                raise RuntimeError("Isolated Studio refused the live Comfy client")

    def _refuse_live(self) -> None:
        if self._test_blocked:
            raise RuntimeError("Isolated Studio test blocked a Comfy request")

    async def healthy(self) -> bool:
        if self._test_blocked:
            return False
        try:
            async with httpx.AsyncClient(timeout=3.0) as c:
                r = await c.get(f"{self.base_url}/system_stats")
                return r.status_code == 200
        except Exception:
            return False

    async def system_stats(self) -> dict:
        async with httpx.AsyncClient(timeout=5.0) as c:
            r = await c.get(f"{self.base_url}/system_stats")
            r.raise_for_status()
            return r.json()

    async def queue_prompt(self, prompt: dict, *, render_control_token: Optional[str] = None) -> str:
        self._refuse_live()
        payload = {"prompt": prompt, "client_id": self.client_id}
        if render_control_token:
            payload['extra_data'] = {'h3_studio_render_token': render_control_token}
        last_err: Exception | None = None
        for attempt in range(3):
            crashed = False
            try:
                async with httpx.AsyncClient(timeout=45.0) as c:
                    r = await c.post(f"{self.base_url}/prompt", json=payload)
                    body = r.text or ""
                    if r.status_code >= 500 or "got itself in trouble" in body.lower():
                        crashed = True
                        raise RuntimeError(
                            "Comfy crashed while accepting the clip. Restart Comfy if the next clip does the same."
                        )
                    if r.status_code >= 400:
                        raise RuntimeError(body)
                    data = r.json()
                    if "error" in data:
                        raise RuntimeError(json.dumps(data["error"]))
                    return data["prompt_id"]
            except RuntimeError as e:
                if not crashed:
                    raise
                last_err = e
            except Exception as e:
                last_err = e
            if attempt == 2:
                break
            if crashed:
                await self.free_memory()
            await asyncio.sleep(1.2 * (attempt + 1))
        raise RuntimeError(f"Comfy queue failed: {last_err}")

    async def history(self, prompt_id: str) -> dict:
        async with httpx.AsyncClient(timeout=30.0) as c:
            r = await c.get(f"{self.base_url}/history/{prompt_id}")
            r.raise_for_status()
            return r.json()

    async def queue_status(self) -> dict:
        async with httpx.AsyncClient(timeout=10.0) as c:
            r = await c.get(f"{self.base_url}/queue")
            r.raise_for_status()
            return r.json()

    def ws_url(self) -> str:
        base = self.base_url
        if base.startswith("https://"):
            return "wss://" + base[len("https://") :] + f"/ws?clientId={self.client_id}"
        if base.startswith("http://"):
            return "ws://" + base[len("http://") :] + f"/ws?clientId={self.client_id}"
        return f"ws://{base}/ws?clientId={self.client_id}"

    async def watch_prompt(
        self,
        prompt_id: str,
        on_progress: Callable[[int, str], Awaitable[None] | None],
        *,
        stop_event: asyncio.Event,
    ) -> None:
        """Listen Comfy WS for sampler progress until stop_event is set."""
        try:
            import websockets
        except ImportError:
            return

        async def _emit(pct: int, label: str, meta: Optional[dict] = None):
            try:
                res = on_progress(pct, label, meta)
            except TypeError:
                res = on_progress(pct, label)
            if asyncio.iscoroutine(res):
                await res

        try:
            async with websockets.connect(self.ws_url(), max_size=8 * 1024 * 1024) as ws:
                while not stop_event.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    except asyncio.CancelledError:
                        return
                    if isinstance(raw, bytes):
                        continue
                    try:
                        msg = json.loads(raw)
                    except Exception:
                        continue
                    mtype = msg.get("type")
                    data = msg.get("data") or {}
                    pid = data.get("prompt_id")
                    if pid and pid != prompt_id:
                        continue
                    if mtype == "progress":
                        value = float(data.get("value") or 0)
                        maxv = float(data.get("max") or 1) or 1.0
                        # True Comfy sampler % (same as ComfyUI progress bar)
                        pct = int(round(100.0 * value / maxv))
                        await _emit(
                            max(0, min(99, pct)),
                            f"sampling {int(value)}/{int(maxv)}",
                            meta={
                                "comfy_step": int(value),
                                "comfy_step_max": int(maxv),
                                "source": "ws",
                            },
                        )
                    elif mtype == "executing":
                        node = data.get("node")
                        if node is None and (not pid or pid == prompt_id):
                            await _emit(99, "finishing", meta={"source": "ws"})
                        elif node in ('c_checkpoint', 'c_video', 'c_finish'):
                            label = {'c_checkpoint': 'saving video/audio checkpoint',
                                     'c_video': 'decoding video/audio',
                                     'c_finish': 'assembling video'}[node]
                            await _emit(99, label, meta={'source': 'ws', 'node_id': node})
                        # ignore mid-graph node ticks — they used to look like stalls
                    elif mtype in ("execution_success", "executed"):
                        if not pid or pid == prompt_id:
                            await _emit(99, "preparing output", meta={"source": "ws"})
                    elif mtype == "execution_error":
                        await _emit(99, "comfy error", meta={"source": "ws"})
                        return
        except asyncio.CancelledError:
            return
        except Exception:
            return

    @staticmethod
    def extract_video_meta(outputs: dict) -> Optional[dict]:
        """Prefer a saved video; loader previews are inputs, never results."""
        if not outputs:
            return None
        candidates = []
        for node_out in outputs.values():
            if not isinstance(node_out, dict):
                continue
            for key in ("gifs", "videos", "images"):
                for item in node_out.get(key) or []:
                    if not isinstance(item, dict):
                        continue
                    if item.get('type') == 'input':
                        continue
                    name = str(item.get("filename") or "")
                    low = name.lower()
                    if key in ("gifs", "videos") or low.endswith(
                        (".mp4", ".webm", ".mkv", ".mov", ".gif", ".webp")
                    ):
                        candidates.append(item)
        return next((item for item in candidates if item.get('type') == 'output'),
                    candidates[0] if candidates else None)

    @staticmethod
    def format_execution_error(messages: Any) -> str:
        """Turn Comfy status.messages into a short human error."""
        text = json.dumps(messages, ensure_ascii=False) if not isinstance(messages, str) else messages
        # Prefer exception_message fields
        try:
            if isinstance(messages, list):
                for m in messages:
                    if isinstance(m, (list, tuple)) and len(m) >= 2 and isinstance(m[1], dict):
                        em = m[1].get("exception_message") or m[1].get("message")
                        et = m[1].get("exception_type") or ""
                        if em:
                            # Drop huge tensor dumps
                            em = str(em)
                            if "tensor(" in em.lower() or len(em) > 280:
                                if "out of memory" in em.lower() or "oom" in em.lower():
                                    return "Out of VRAM (CUDA OOM) — lower the quality or free Comfy memory"
                                if "shape" in em.lower():
                                    return f"{et}: tensor/shape mismatch (first_frame size?)".strip(": ")
                                # CUDA errors append a long debugging boilerplate; the cause is the first line.
                                head = next((line.strip() for line in em.splitlines() if line.strip()), "")
                                if head and "tensor(" not in head.lower():
                                    head = head if len(head) <= 200 else head[:200] + "…"
                                    return f"{et}: {head}".strip(": ")
                                return (f"{et}: Comfy node error (details shortened)".strip(": ")
                                        or "Comfy node error")
                            return f"{et}: {em}".strip(": ")
        except Exception:
            pass
        compact = text.replace("\\n", " ")
        if "out of memory" in compact.lower():
            return "VRAM yetersiz (CUDA OOM)"
        return (compact[-400:] if len(compact) > 400 else compact) or "Comfy execution error"

    async def cancel_prompt(self, prompt_id: str) -> None:
        """Remove this pending prompt or interrupt only this running prompt."""
        async with httpx.AsyncClient(timeout=10.0) as c:
            response = await c.post(f"{self.base_url}/queue", json={"delete": [prompt_id]})
            response.raise_for_status()
            response = await c.post(f"{self.base_url}/interrupt", json={"prompt_id": prompt_id})
            response.raise_for_status()

    async def queue_job(self, job: dict, graph: dict, **options):
        """Close the Stop race while POST /prompt is awaiting its identifier."""
        if job.get('status') == 'cancelled':
            return None
        prompt_id = await self.queue_prompt(graph, **options)
        job['prompt_id'] = prompt_id
        if job.get('status') == 'cancelled':
            await self.cancel_prompt(prompt_id)
            return None
        return prompt_id

    async def interrupt(self) -> None:
        async with httpx.AsyncClient(timeout=10.0) as c:
            await c.post(f"{self.base_url}/interrupt")

    async def free_memory(self, *, unload_models: bool = True) -> bool:
        """Unload H3 weights and empty CUDA cache (ComfyUI POST /free)."""
        payload = {"unload_models": unload_models, "free_memory": True}
        try:
            async with httpx.AsyncClient(timeout=60.0) as c:
                r = await c.post(f"{self.base_url}/free", json=payload)
                return r.status_code < 400
        except Exception:
            return False

    async def upload_image(self, path: Path, name: Optional[str] = None) -> str:
        filename = name or path.name
        last_err: Exception | None = None
        for attempt in range(4):
            try:
                async with httpx.AsyncClient(timeout=120.0) as c:
                    with path.open("rb") as f:
                        r = await c.post(
                            f"{self.base_url}/upload/image",
                            files={"image": (filename, f, "image/png")},
                            data={"overwrite": "true"},
                        )
                    r.raise_for_status()
                    data = r.json()
                    return data.get("name") or filename
            except Exception as e:
                last_err = e
                await asyncio.sleep(1.2 * (attempt + 1))
        raise RuntimeError(f"Comfy upload failed: {last_err}")

    async def upload_video(self, path: Path, name: Optional[str] = None) -> str:
        """Upload a video into Comfy input/ (same endpoint as images; LoadVideo reads it)."""
        filename = name or path.name
        mime = "video/mp4"
        low = filename.lower()
        if low.endswith(".webm"):
            mime = "video/webm"
        elif low.endswith(".mov"):
            mime = "video/quicktime"
        last_err: Exception | None = None
        for attempt in range(4):
            try:
                async with httpx.AsyncClient(timeout=300.0) as c:
                    with path.open("rb") as f:
                        r = await c.post(
                            f"{self.base_url}/upload/image",
                            files={"image": (filename, f, mime)},
                            data={"overwrite": "true"},
                        )
                    r.raise_for_status()
                    data = r.json()
                    return data.get("name") or filename
            except Exception as e:
                last_err = e
                await asyncio.sleep(1.2 * (attempt + 1))
        raise RuntimeError(f"Comfy video upload failed: {last_err}")

    async def upload_audio(self, path: Path, name: Optional[str] = None) -> str:
        """Upload audio into Comfy input/ (same endpoint as images; LoadAudio reads it)."""
        filename = name or path.name
        mime = "audio/wav"
        low = filename.lower()
        if low.endswith(".mp3"):
            mime = "audio/mpeg"
        elif low.endswith(".flac"):
            mime = "audio/flac"
        elif low.endswith(".ogg"):
            mime = "audio/ogg"
        elif low.endswith(".m4a"):
            mime = "audio/mp4"
        elif low.endswith(".aac"):
            mime = "audio/aac"
        last_err: Exception | None = None
        for attempt in range(4):
            try:
                async with httpx.AsyncClient(timeout=180.0) as c:
                    with path.open("rb") as f:
                        r = await c.post(
                            f"{self.base_url}/upload/image",
                            files={"image": (filename, f, mime)},
                            data={"overwrite": "true"},
                        )
                    r.raise_for_status()
                    data = r.json()
                    return data.get("name") or filename
            except Exception as e:
                last_err = e
                await asyncio.sleep(1.2 * (attempt + 1))
        raise RuntimeError(f"Comfy audio upload failed: {last_err}")

    async def download_view(
        self, filename: str, subfolder: str = "", type_: str = "output", dest: Path = None
    ) -> Path:
        params = {"filename": filename, "subfolder": subfolder, "type": type_}
        async with httpx.AsyncClient(timeout=300.0) as c:
            r = await c.get(f"{self.base_url}/view", params=params)
            r.raise_for_status()
            dest = dest or Path(filename)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(r.content)
            return dest


def build_t2v_prompt(
    *,
    text: str,
    width: int = 1344,
    height: int = 768,
    length: int = 124,
    seed: int = 0,
    steps: int = 20,
    sampler: str = "res_multistep",
    scheduler: str = "simple",
    first_frame_name: Optional[str] = None,
    last_frame_name: Optional[str] = None,
    models: Optional[dict] = None,
    filename_prefix: str = "video/H3_Studio",
    silent_audio: bool = False,
    lora_name: Optional[str] = None,
    lora_strength: float = 0.75,
    sage_attention: Optional[str] = "auto",
    post_pass: str = "",
    fast_preview_tae: Optional[str] = None,
) -> dict[str, Any]:
    """Build FL2VA graph. silent_audio skips AudioVAE load + VAEDecodeAudio (faster end)."""
    want_beta57 = str(scheduler) == "beta57"
    if want_beta57:
        scheduler = "simple"
        sampler = "euler"
    m = {**DEFAULT_MODELS, **(models or {})}
    g: dict[str, Any] = {
        "6": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": m["unet"], "weight_dtype": "default"},
        },
        "13": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": m["clip"],
                "type": "minimax",
                "device": "default",
            },
        },
        "11": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": m["vae"]},
        },
        "104": {
            "class_type": "MiniMaxH3ImageToVideo",
            "inputs": {
                "clip": ["13", 0],
                "vae": ["11", 0],
                "prompt": text,
                "width": width,
                "height": height,
                "length": length,
            },
        },
        "16": {
            "class_type": "BasicGuider",
            "inputs": {"model": ["6", 0], "conditioning": ["104", 0]},
        },
        "17": {
            "class_type": "KSamplerSelect",
            "inputs": {"sampler_name": sampler},
        },
        "9": {
            "class_type": "BasicScheduler",
            "inputs": {
                "model": ["6", 0],
                "scheduler": scheduler,
                "steps": steps,
                "denoise": 1.0,
            },
        },
        "15": {
            "class_type": "RandomNoise",
            "inputs": {"noise_seed": seed},
        },
        "14": {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {
                "noise": ["15", 0],
                "guider": ["16", 0],
                "sampler": ["17", 0],
                "sigmas": ["9", 0],
                "latent_image": ["104", 1],
            },
        },
        "10": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["14", 0], "vae": ["11", 0]},
        },
        "92": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["91", 0],
                "filename_prefix": filename_prefix,
                "format": "auto",
                "codec": "auto",
            },
        },
    }
    if silent_audio:
        # Skip AudioVAE + VAEDecodeAudio — CreateVideo images-only (no SFX track).
        # Sampler still runs joint latent; decode/mux audio cost is what we cut.
        g["91"] = {
            "class_type": "CreateVideo",
            "inputs": {
                "images": ["10", 0],
                "fps": 24.0,
            },
        }
    else:
        g["24"] = {
            "class_type": "VAELoader",
            "inputs": {"vae_name": m["audio_vae"]},
        }
        g["23"] = {
            "class_type": "VAEDecodeAudio",
            "inputs": {"samples": ["14", 0], "vae": ["24", 0]},
        }
        g["91"] = {
            "class_type": "CreateVideo",
            "inputs": {
                "images": ["10", 0],
                "audio": ["23", 0],
                "fps": 24.0,
            },
        }
    if first_frame_name:
        g["200"] = {
            "class_type": "LoadImage",
            "inputs": {"image": first_frame_name},
        }
        g["104"]["inputs"]["first_frame"] = ["200", 0]
    if last_frame_name:
        g["201"] = {
            "class_type": "LoadImage",
            "inputs": {"image": last_frame_name},
        }
        g["104"]["inputs"]["last_frame"] = ["201", 0]
    if fast_preview_tae:
        # Draft-only: bypass the expensive full video VAE. Never used for finals.
        _add_tae_decode(g, fast_preview_tae)
    graph = apply_image_post(
        apply_sage_attention(apply_lora(g, lora_name, lora_strength), sage_attention),
        post_pass=post_pass,
    )
    if want_beta57:
        graph = apply_beta57(graph, steps=steps)
    return graph


def apply_beta57(graph: dict[str, Any], *, steps: int | None = None) -> dict[str, Any]:
    """Replace a compatible BasicScheduler with BetaSamplingScheduler alpha=0.5 beta=0.7.

    Full denoise is implicit: the built-in node has no denoise input. Standard
    BasicScheduler beta (0.6/0.6) is a different schedule and is not substituted.
    """
    sampler = next((node for node in graph.values() if node.get("class_type") == "SamplerCustomAdvanced"), None)
    if not sampler:
        raise ValueError("Beta 57 needs a SamplerCustomAdvanced sigmas input")
    sigmas = (sampler.get("inputs") or {}).get("sigmas")
    if not (isinstance(sigmas, list) and len(sigmas) == 2):
        raise ValueError("Beta 57 needs a compatible sigmas input")
    sched_id = str(sigmas[0])
    node = graph.get(sched_id) or {}
    kind = str(node.get("class_type") or "")
    if kind not in ("BasicScheduler", "BetaSamplingScheduler"):
        raise ValueError("Beta 57 cannot attach: sigmas input is not a compatible scheduler")
    inputs = dict(node.get("inputs") or {})
    model = inputs.get("model")
    if not model:
        raise ValueError("Beta 57 needs the existing model connection")
    try:
        step_count = int(steps if steps is not None else inputs.get("steps") or 20)
    except (TypeError, ValueError) as exc:
        raise ValueError("Beta 57 needs the selected step count") from exc
    graph[sched_id] = {
        "class_type": "BetaSamplingScheduler",
        "inputs": {
            "model": model,
            "steps": step_count,
            "alpha": 0.5,
            "beta": 0.7,
        },
    }
    sampler_id = str((sampler.get("inputs") or {}).get("sampler", ["17", 0])[0])
    select = graph.get(sampler_id)
    if select and select.get("class_type") == "KSamplerSelect":
        select.setdefault("inputs", {})["sampler_name"] = "euler"
    return graph


MULTISHOT_MAX_SHOTS = 8
MULTISHOT_PACK = "ComfyUI-H3-Multishot"
MULTISHOT_SAMPLER = "H3MultishotSampler"


def detect_multishot_pack(comfy_root: Optional[Path] = None) -> bool:
    """True when jlucasmcrell's Seamless Chain pack is on disk (Comfy must restart to load it)."""
    root = Path(comfy_root) if comfy_root else Path(__file__).resolve().parents[2] / "app"
    return (root / "custom_nodes" / MULTISHOT_PACK / "__init__.py").is_file()


def _add_tae_decode(g: dict[str, Any], tae_name: str) -> None:
    """H3TAEDecode needs the plain video latent; the H3 sampler emits a joint AV NestedTensor."""
    g["10s"] = {"class_type": "LTXVSeparateAVLatent", "inputs": {"av_latent": ["14", 0]}}
    g["10"] = {
        "class_type": "H3TAEDecode",
        "inputs": {"samples": ["10s", 0], "tae_name": tae_name},
    }


def detect_h3_tae(comfy_root: Optional[Path] = None) -> Optional[str]:
    """Name of an installed H3 tiny decoder; never substitute it for final renders."""
    root = Path(comfy_root) if comfy_root else Path(__file__).resolve().parents[2] / "app"
    folder = root / "models" / "vae_approx"
    if not folder.is_dir():
        return None
    for path in sorted(folder.glob("taeh3*.safetensors")):
        if path.is_file() and path.stat().st_size > 0:
            return path.name
    return None


def build_multishot_prompt(
    *,
    script: str,
    width: int = 1344,
    height: int = 768,
    frames_per_shot: int = 124,
    seed: int = 0,
    steps: int = 20,
    sampler: str = "res_multistep",
    scheduler: str = "simple",
    shot_count: int = 0,
    models: Optional[dict] = None,
    filename_prefix: str = "video/H3_Studio",
    silent_audio: bool = False,
    lora_name: Optional[str] = None,
    lora_strength: float = 0.75,
    sage_attention: Optional[str] = "auto",
    start_image_name: Optional[str] = None,
    post_pass: str = "",
    chain_normalize: bool = True,
    voice_names: Optional[list[str]] = None,
    preview_first_shot: bool = True,
) -> dict[str, Any]:
    """CORE Seamless Chain: H3MultishotSampler (last-frame weld, no Motion-Context).

    script: one prompt per shot, '---' on its own line (or JSON {"prompts": [...]}).
    shot_count 0 = one sampled shot per script block (pack max 8).
    """
    if str(scheduler) == "beta57":
        raise ValueError("Beta 57 needs a compatible sigmas input; this graph has none")
    m = {**DEFAULT_MODELS, **(models or {})}
    g: dict[str, Any] = {
        "6": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": m["unet"], "weight_dtype": "default"},
        },
        "13": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": m["clip"],
                "type": "minimax",
                "device": "default",
            },
        },
        "11": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": m["vae"]},
        },
        "24": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": m["audio_vae"]},
        },
        "104": {
            "class_type": MULTISHOT_SAMPLER,
            "inputs": {
                "model": ["6", 0],
                "clip": ["13", 0],
                "video_vae": ["11", 0],
                "audio_vae": ["24", 0],
                "script": script,
                "shot_count": int(shot_count or 0),
                "width": width,
                "height": height,
                "frames_per_shot": frames_per_shot,
                "seed": seed,
                "steps": steps,
                "seed_per_shot": True,
                "sampler_name": sampler,
                "scheduler": scheduler,
                "save_every_shot": False,
                "preview_first_shot": bool(preview_first_shot),
            },
        },
        "92": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["91", 0],
                "filename_prefix": filename_prefix,
                "format": "auto",
                "codec": "auto",
            },
        },
    }
    if silent_audio:
        g["91"] = {
            "class_type": "CreateVideo",
            "inputs": {
                "images": ["104", 0],
                "fps": 24.0,
            },
        }
    else:
        g["91"] = {
            "class_type": "CreateVideo",
            "inputs": {
                "images": ["104", 0],
                "audio": ["104", 1],
                "fps": 24.0,
            },
        }
    if start_image_name:
        g["200"] = {
            "class_type": "LoadImage",
            "inputs": {"image": start_image_name},
        }
        g["104"]["inputs"]["start_image"] = ["200", 0]
    voice_keys = ("voice_ref", "voice_ref_2", "voice_ref_3")
    for i, vname in enumerate([n for n in (voice_names or []) if n][:3]):
        nid = str(210 + i)
        g[nid] = {
            "class_type": "LoadAudio",
            "inputs": {"audio": vname},
        }
        g["104"]["inputs"][voice_keys[i]] = [nid, 0]
    return apply_image_post(
        apply_sage_attention(apply_lora(g, lora_name, lora_strength), sage_attention),
        post_pass=post_pass,
        chain_normalize=chain_normalize,
    )


def build_ref2va_prompt(
    *,
    text: str,
    ref_image_names: Optional[list[str]] = None,
    ref_video_names: Optional[list[str]] = None,
    ref_audio_names: Optional[list[str]] = None,
    width: int = 1344,
    height: int = 768,
    length: int = 124,
    seed: int = 0,
    steps: int = 20,
    sampler: str = "res_multistep",
    scheduler: str = "simple",
    ref_image_size: str = "match",
    models: Optional[dict] = None,
    filename_prefix: str = "video/H3_Studio_Ref",
    silent_audio: bool = False,
    include_video_audio: bool = True,
    lora_name: Optional[str] = None,
    lora_strength: float = 0.75,
    sage_attention: Optional[str] = "auto",
    post_pass: str = "",
    fast_preview_tae: Optional[str] = None,
) -> dict[str, Any]:
    """Build Ref2VA graph (MiniMaxH3ReferenceToVideo + Ref2VA UNET).

    Videos: LoadVideo → GetVideoComponents → IMAGE (+ optional AUDIO) into
    ref_videos / ref_video_audios (Comfy object_info: ref_video is IMAGE).
    """
    want_beta57 = str(scheduler) == "beta57"
    if want_beta57:
        scheduler = "simple"
        sampler = "euler"
    ref_image_names = list(ref_image_names or [])
    ref_video_names = list(ref_video_names or [])
    ref_audio_names = list(ref_audio_names or [])
    if not ref_image_names and not ref_video_names and not ref_audio_names:
        raise ValueError("Ref2VA needs at least 1 reference image or video")
    if len(ref_image_names) > 9:
        raise ValueError("At most 9 reference images")
    if len(ref_video_names) > 3:
        raise ValueError("At most 3 reference videos")
    if len(ref_audio_names) > 3:
        raise ValueError("At most 3 reference audio files")
    size_mode = "max" if str(ref_image_size).lower() == "max" else "match"
    m = {**REF2VA_MODELS, **(models or {})}
    g: dict[str, Any] = {
        "6": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": m["unet"], "weight_dtype": "default"},
        },
        "13": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": m["clip"],
                "type": "minimax",
                "device": "default",
            },
        },
        "11": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": m["vae"]},
        },
        "24": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": m["audio_vae"]},
        },
        "104": {
            "class_type": "MiniMaxH3ReferenceToVideo",
            "inputs": {
                "clip": ["13", 0],
                "vae": ["11", 0],
                "audio_vae": ["24", 0],
                "prompt": text,
                "width": width,
                "height": height,
                "length": length,
                "ref_image_size": size_mode,
            },
        },
        "16": {
            "class_type": "BasicGuider",
            "inputs": {"model": ["6", 0], "conditioning": ["104", 0]},
        },
        "17": {
            "class_type": "KSamplerSelect",
            "inputs": {"sampler_name": sampler},
        },
        "9": {
            "class_type": "BasicScheduler",
            "inputs": {
                "model": ["6", 0],
                "scheduler": scheduler,
                "steps": steps,
                "denoise": 1.0,
            },
        },
        "15": {
            "class_type": "RandomNoise",
            "inputs": {"noise_seed": seed},
        },
        "14": {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {
                "noise": ["15", 0],
                "guider": ["16", 0],
                "sampler": ["17", 0],
                "sigmas": ["9", 0],
                "latent_image": ["104", 1],
            },
        },
        "10": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["14", 0], "vae": ["11", 0]},
        },
        "92": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["91", 0],
                "filename_prefix": filename_prefix,
                "format": "auto",
                "codec": "auto",
            },
        },
    }
    for i, name in enumerate(ref_image_names):
        nid = str(200 + i)
        g[nid] = {
            "class_type": "LoadImage",
            "inputs": {"image": name},
        }
        g["104"]["inputs"][f"ref_images.ref_image_{i}"] = [nid, 0]

    # Video refs: LoadVideo (file in Comfy input/) → frames + embedded audio
    for i, vname in enumerate(ref_video_names):
        load_id = str(300 + i * 2)
        split_id = str(301 + i * 2)
        g[load_id] = {
            "class_type": "LoadVideo",
            "inputs": {"file": vname},
        }
        g[split_id] = {
            "class_type": "GetVideoComponents",
            "inputs": {"video": [load_id, 0]},
        }
        g["104"]["inputs"][f"ref_videos.ref_video_{i}"] = [split_id, 0]
        if include_video_audio:
            g["104"]["inputs"][f"ref_video_audios.ref_video_audio_{i}"] = [
                split_id,
                1,
            ]

    for i, aname in enumerate(ref_audio_names):
        nid = str(400 + i)
        g[nid] = {"class_type": "LoadAudio", "inputs": {"audio": aname}}
        g["104"]["inputs"][f"ref_audios.ref_audio_{i}"] = [nid, 0]

    if silent_audio:
        g["91"] = {
            "class_type": "CreateVideo",
            "inputs": {
                "images": ["10", 0],
                "fps": 24.0,
            },
        }
    else:
        g["23"] = {
            "class_type": "VAEDecodeAudio",
            "inputs": {"samples": ["14", 0], "vae": ["24", 0]},
        }
        g["91"] = {
            "class_type": "CreateVideo",
            "inputs": {
                "images": ["10", 0],
                "audio": ["23", 0],
                "fps": 24.0,
            },
        }
    if fast_preview_tae:
        _add_tae_decode(g, fast_preview_tae)
    graph = apply_image_post(
        apply_sage_attention(apply_lora(g, lora_name, lora_strength), sage_attention),
        post_pass=post_pass,
    )
    if want_beta57:
        graph = apply_beta57(graph, steps=steps)
    return graph


def add_h3_first_frame_guide(graph: dict[str, Any], first_frame_name: str) -> dict[str, Any]:
    """Anchor frame zero on a Ref2VA graph while retaining its identity references."""
    if not first_frame_name:
        raise ValueError("Continue needs a start frame")
    if graph.get("104", {}).get("class_type") != "MiniMaxH3ReferenceToVideo":
        raise ValueError("The first-frame guide requires the Ref2VA graph")
    graph["450"] = {"class_type": "LoadImage", "inputs": {"image": first_frame_name}}
    graph["451"] = {
        "class_type": "MiniMaxH3AddGuide",
        "inputs": {
            "positive": ["104", 0],
            "latent": ["104", 1],
            "vae": ["11", 0],
            "image": ["450", 0],
            "frame_idx": 0,
        },
    }
    graph["16"]["inputs"]["conditioning"] = ["451", 0]
    return graph


def detect_vfi_model(comfy_root: Optional[Path] = None) -> Optional[str]:
    """First FILM/RIFE file in models/frame_interpolation, if any."""
    root = Path(comfy_root) if comfy_root else Path(__file__).resolve().parents[2] / "app"
    folder = root / "models" / "frame_interpolation"
    if not folder.is_dir():
        return None
    for p in sorted(folder.iterdir()):
        if p.is_file() and p.suffix.lower() in (".pth", ".pt", ".safetensors", ".ckpt"):
            return p.name
    return None


def apply_image_post(
    g: dict[str, Any],
    *,
    post_pass: str = "",
    chain_normalize: bool = False,
    fps: float = 24.0,
) -> dict[str, Any]:
    """Optional H3ChainNormalize + one post-pass before CreateVideo."""
    create = g.get("91")
    if not isinstance(create, dict):
        return g
    inputs = create.setdefault("inputs", {})
    src = inputs.get("images")
    if not src:
        return g
    nid = 80
    if chain_normalize:
        g[str(nid)] = {
            "class_type": "H3ChainNormalize",
            "inputs": {
                "images": src,
                "baseline_seconds": 10.0,
                "skip_seconds": 2.0,
                "fps": float(fps),
                "strength": 1.0,
                "deadband": 1.06,
                "ema": 0.10,
                "colour_match": True,
            },
        }
        src = [str(nid), 0]
        nid += 1
    kind = str(post_pass or "").strip().lower()
    if kind == "vfi":
        model = detect_vfi_model()
        if model:
            g[str(nid)] = {
                "class_type": "FrameInterpolationModelLoader",
                "inputs": {"model_name": model},
            }
            g[str(nid + 1)] = {
                "class_type": "FrameInterpolate",
                "inputs": {
                    "interp_model": [str(nid), 0],
                    "images": src,
                    "multiplier": 2,
                },
            }
            src = [str(nid + 1), 0]
            inputs["fps"] = float(fps) * 2
            nid += 2
        else:
            kind = ""
    if kind == "upscale":
        g[str(nid)] = {
            "class_type": "ImageScaleBy",
            "inputs": {
                "image": src,
                "upscale_method": "lanczos",
                "scale_by": 1.5,
            },
        }
        src = [str(nid), 0]
    inputs["images"] = src
    return g


def apply_lora(
    g: dict[str, Any],
    lora_name: Optional[str],
    strength: float = 0.75,
) -> dict[str, Any]:
    """Patch UNET with the adapter's compatible loader; rewire model users."""
    names = [Path(part).name.strip() for part in str(lora_name or "").split("|") if Path(part).name.strip()][:5]
    if not names:
        return g
    try:
        st = float(strength)
    except (TypeError, ValueError):
        st = 0.75
    from lib.loras import find_spec
    names.sort(key=lambda name: not bool((find_spec(file=name) or {}).get("engine_patch")))
    src = ["6", 0]
    for i, name in enumerate(names):
        weight = float(strength.get(name, 0.75)) if isinstance(strength, dict) else st
        nid = "7" if i == 0 else f"lora_stack_{i + 1}"
        spec = find_spec(file=name) or {}
        if spec.get("engine_patch") == "hyperflow":
            g[nid] = {"class_type": "ApplyHyperFlowH3", "inputs": {
                "model": src, "hyperflow_file": name, "strength": weight,
                "lora_mode": "bypass", "variant": "pruned", "download_if_missing": False,
                "verbose": False, "experimental_curve_refit": True}}
            g["14"]["inputs"]["sigmas"] = [nid, 1]
            g["17"]["inputs"]["sampler_name"] = "euler"
        elif name == "lightx2v_hybrid-4to8step-Turbo_r48.safetensors":
            g[nid] = {"class_type": "H3StudioHybridLora", "inputs": {
                "model": src, "lora_name": name, "strength_model": weight}}
        else:
            g[nid] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": src, "lora_name": name, "strength_model": weight}}
        for other_id, node in g.items():
            if other_id == nid:
                continue
            inputs = (node or {}).get("inputs") or {}
            if inputs.get("model") == src:
                inputs["model"] = [nid, 0]
        src = [nid, 0]
    return g


def detect_sage_mode(comfy_root: Optional[Path] = None) -> Optional[str]:
    """Pick a KJNodes sage mode if Comfy env actually has the package."""
    root = Path(comfy_root) if comfy_root else Path(__file__).resolve().parents[2] / "app"
    if not (root / "custom_nodes" / "ComfyUI-KJNodes").exists():
        return None
    env = root / "env"
    sps: list[Path] = []
    win = env / "Lib" / "site-packages"
    if win.exists():
        sps.append(win)
    sps.extend(sorted(env.glob("lib/python*/site-packages")))
    for sp in sps:
        if (sp / "sageattn3").exists() or any(sp.glob("sageattn3*.dist-info")):
            return "sageattn3"
        if (sp / "sageattention").exists() or any(sp.glob("sageattention*.dist-info")):
            return "auto" if sage_supports_gpu(sp / "sageattention") else None
    return None


_CUDA_SM = (50, 52, 53, 60, 61, 62, 70, 72, 75, 80, 86, 87, 89, 90, 100, 101, 103, 110, 120, 121)
_sage_arch_cache: dict[tuple, frozenset] = {}
_gpu_sm_cache: list[Optional[int]] = []


def cuda_binary_archs(blob: bytes) -> set[int]:
    """SM versions of the cubins embedded in a CUDA extension (.so / .pyd).

    Compressed fatbins hide their cubins, so an empty set means "unknown".
    """
    found: set[int] = set()
    i = blob.find(b"\x7fELF")
    while i != -1:
        hdr = blob[i:i + 52]
        if len(hdr) == 52 and hdr[4] == 2 and struct.unpack_from("<H", hdr, 18)[0] == 190:
            flags = struct.unpack_from("<I", hdr, 48)[0]
            for sm in ((flags >> 8) & 0xFF, flags & 0xFF):
                if sm in _CUDA_SM:
                    found.add(sm)
                    break
        i = blob.find(b"\x7fELF", i + 4)
    return found


def _gpu_sm() -> Optional[int]:
    if not _gpu_sm_cache:
        sm = None
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"],
                capture_output=True, text=True, timeout=10,
            ).stdout.strip().splitlines()
            major, minor = out[0].strip().split(".")
            sm = int(major) * 10 + int(minor)
        except Exception:
            sm = None
        _gpu_sm_cache.append(sm)
    return _gpu_sm_cache[0]


def sage_supports_gpu(pkg: Path, gpu_sm: Optional[int] = None) -> bool:
    """False only when the installed SageAttention build provably lacks kernels
    for this GPU (cubins run on the same major arch with an equal or newer minor)."""
    gpu_sm = _gpu_sm() if gpu_sm is None else gpu_sm
    if gpu_sm is None:
        return True
    try:
        libs = sorted(p for p in Path(pkg).glob("*") if p.suffix in (".so", ".pyd"))
        key = tuple((str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in libs)
        if key not in _sage_arch_cache:
            archs: set[int] = set()
            for p in libs:
                archs |= cuda_binary_archs(p.read_bytes())
            _sage_arch_cache[key] = frozenset(archs)
        archs = _sage_arch_cache[key]
    except OSError:
        return True
    if not archs:
        return True
    return any(a // 10 == gpu_sm // 10 and a % 10 <= gpu_sm % 10 for a in archs)


_SAGE_MODES = (
    "auto", "sageattn_qk_int8_pv_fp16_cuda", "sageattn_qk_int8_pv_fp16_triton",
    "sageattn_qk_int8_pv_fp8_cuda", "sageattn_qk_int8_pv_fp8_cuda++",
    "sageattn3", "sageattn3_per_block_mean",
)


def apply_sage_attention(
    g: dict[str, Any],
    mode: Optional[str] = "auto",
    *,
    comfy_root: Optional[Path] = None,
) -> dict[str, Any]:
    """Low-VRAM MLP chunk (optional), then Sage, Sol sparse, then Spectrum.

    Low-VRAM sits closest to the UNET loader. Sparse chains on top of Sage so
    its dense fallback still runs Sage.
    """
    settings = h3_acceleration.load_settings()
    if settings.get("low_vram_enabled"):
        g = apply_low_vram(
            g,
            memory_profile=settings.get("low_vram_profile") or "low_vram",
            block_prefetch=settings.get("low_vram_prefetch") or "keep",
        )
    sage = str(mode or "").strip()
    if sage == "auto":
        sage = detect_sage_mode(comfy_root) or ""
    if sage in _SAGE_MODES:
        g = _insert_h3_model_patch(g, "PathchSageAttentionKJ", {"sage_attention": sage})
    if settings["sparse_enabled"]:
        g = apply_sparse_attention(g)
    return apply_spectrum(g, blend_weight=settings["spectrum_blend_weight"]) if settings["spectrum_enabled"] else g


def _insert_h3_model_patch(g: dict[str, Any], class_type: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """Insert a model patch before the sampler, only in native H3 graphs."""
    loaders = [n for n in g.values() if n.get("class_type") == "UNETLoader"]
    def is_h3_loader(node):
        filename = str(node.get("inputs", {}).get("unet_name", "")).replace("\\", "/").rsplit("/", 1)[-1]
        normalized = "".join(char for char in filename.lower() if char.isalnum())
        return normalized.startswith("minimaxh3")
    if not any(is_h3_loader(n) for n in loaders):
        return g
    guider = next((n for n in g.values() if n.get("class_type") == "BasicGuider"), None)
    if not guider or "model" not in guider.get("inputs", {}):
        return g
    source = guider["inputs"]["model"]
    node_id = str(max((int(k) for k in g if str(k).isdigit()), default=0) + 1)
    for n in g.values():
        if n.get("class_type") in ("BasicGuider", "BasicScheduler") and n.get("inputs", {}).get("model") == source:
            n["inputs"]["model"] = [node_id, 0]
    g[node_id] = {"class_type": class_type, "inputs": {"model": source, **inputs}}
    return g


def apply_sparse_attention(g: dict[str, Any]) -> dict[str, Any]:
    """ComfyUI core Sol-Attn block sparse attention with its node defaults."""
    return _insert_h3_model_patch(g, "BlockSparseAttention", {
        "selection": "sol-attn", "selection.tau": 1.3,
        "start_percent": 0.2, "end_percent": 1.0, "dense_blocks": "",
        "min_tokens": 12288, "extra_tokens": 256,
        "sink_conditioning": "exact_kv_and_rows", "verbose": True,
    })


def apply_low_vram(
    g: dict[str, Any],
    *,
    memory_profile: str = "low_vram",
    block_prefetch: str = "keep",
) -> dict[str, Any]:
    """Chunk H3 MLP tokens to cut peak activation VRAM (ComfyUI-MiniMaxH3-LowVRAM)."""
    profile = memory_profile if memory_profile in h3_acceleration.LOW_VRAM_PROFILES else "low_vram"
    prefetch = "disable" if block_prefetch == "disable" else "keep"
    return _insert_h3_model_patch(g, "MiniMaxH3LowVRAM", {
        "enabled": True,
        "memory_profile": profile,
        "custom_chunk_tokens": 8192,
        "block_prefetch": prefetch,
        "verbose": False,
    })


def apply_spectrum(g: dict[str, Any], *, blend_weight: float = 0.5) -> dict[str, Any]:
    """Add the reviewed Spectrum defaults after LoRAs, only to native H3 graphs."""
    return _insert_h3_model_patch(g, "SpectrumApplyMiniMaxH3", {
        "enabled": True, "blend_weight": blend_weight,
        "degree": 1, "ridge_lambda": 0.1, "window_size": 2.0,
        "flex_window": 0.75, "warmup_steps": 1, "tail_actual_steps": 1,
        "max_history": 8, "debug": False, "history_storage": "system_ram",
        "audio_blend_weight": 0.0, "offline_smoothing_replay": True,
    })
