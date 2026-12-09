"""Phone / Telegram notifications for H3 Studio production events.

Primary: Telegram bot (same setup as AkiFactory data/telegram.json).
Optional: ntfy.sh topic push.
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
from pathlib import Path
from typing import Any, Optional

import httpx

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "provider": "telegram",  # telegram | ntfy
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "telegram_bot_username": "",
    "ntfy_server": "https://ntfy.sh",
    "ntfy_topic": "",
    "on_batch_done": True,
    "on_each_clip": False,
    "on_error": True,
    "akifactory_path": "",  # optional override to telegram.json
}

# Common AkiFactory locations on this machine
_AKIFACTORY_TELEGRAM_CANDIDATES = (
    Path(r"C:\Users\ERDIN\Desktop\AkiFactory\data\telegram.json"),
    Path.home() / "Desktop" / "AkiFactory" / "data" / "telegram.json",
    Path.home() / "OneDrive" / "Desktop" / "AkiFactory" / "data" / "telegram.json",
)


def default_topic() -> str:
    return "h3-" + secrets.token_urlsafe(8).lower().replace("_", "").replace("-", "")[:14]


def video_send_form(width: int, height: int, job_id: str = "") -> dict[str, str]:
    """Telegram shows a square bubble unless sendVideo carries the real frame size."""
    form = {"supports_streaming": "true"}
    if width > 0 and height > 0:
        form["width"] = str(int(width))
        form["height"] = str(int(height))
    if job_id:
        clip = job_id[:36]
        form["reply_markup"] = json.dumps({
            "inline_keyboard": [
                [
                    {"text": "Orta · 768p · 20", "callback_data": f"h3m:{clip}"[:64]},
                    {"text": "Kaliteli · 1088p · 20", "callback_data": f"h3k:{clip}"[:64]},
                ],
                [{"text": "Yeniden üret · aynı ayar", "callback_data": f"h3r:{clip}"[:64]}],
            ]
        })
    return form


def _video_dimensions(path: Path) -> tuple[int, int]:
    try:
        from .video_labels import probe
        info = probe(path)
        return int(info.get("width") or 0), int(info.get("height") or 0)
    except Exception:
        return 0, 0


def _mask_token(token: str) -> str:
    t = (token or "").strip()
    if not t:
        return ""
    if len(t) <= 12:
        return "••••"
    return f"{t[:6]}…{t[-4:]}"


class NotifyService:
    def __init__(self, path: Path):
        self.path = path
        self._cfg = self.load()
        self._quality_handler = None

    def set_quality_handler(self, handler) -> None:
        self._quality_handler = handler

    def load(self) -> dict[str, Any]:
        cfg = dict(DEFAULTS)
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for k in DEFAULTS:
                        if k in raw:
                            cfg[k] = raw[k]
        except Exception:
            pass
        # First run: pull AkiFactory telegram.json if we have no token yet
        if not (cfg.get("telegram_bot_token") or "").strip():
            imported = self._read_akifactory_telegram(cfg.get("akifactory_path") or "")
            if imported:
                cfg["telegram_bot_token"] = imported.get("bot_token") or ""
                cfg["telegram_chat_id"] = str(imported.get("chat_id") or "")
                cfg["telegram_bot_username"] = imported.get("bot_username") or ""
                cfg["provider"] = "telegram"
                if imported.get("enabled") is not None:
                    cfg["enabled"] = bool(imported.get("enabled"))
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    self.path.write_text(
                        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
                    )
                except Exception:
                    pass
        if not (cfg.get("ntfy_topic") or "").strip():
            cfg["ntfy_topic"] = default_topic()
        self._cfg = cfg
        return cfg

    def _read_akifactory_telegram(self, override: str = "") -> Optional[dict[str, Any]]:
        paths: list[Path] = []
        if override:
            p = Path(override)
            paths.append(p if p.name.endswith(".json") else p / "data" / "telegram.json")
        env = (os.environ.get("AKIFACTORY_TELEGRAM_JSON") or "").strip()
        if env:
            paths.append(Path(env))
        paths.extend(_AKIFACTORY_TELEGRAM_CANDIDATES)
        for p in paths:
            try:
                if not p.is_file():
                    continue
                raw = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and (raw.get("bot_token") or "").strip():
                    return raw
            except Exception:
                continue
        return None

    def import_akifactory(self, path: str = "") -> dict[str, Any]:
        imported = self._read_akifactory_telegram(path)
        if not imported:
            raise FileNotFoundError(
                "AkiFactory telegram.json not found — check the path"
            )
        return self.save(
            {
                "enabled": True,
                "provider": "telegram",
                "telegram_bot_token": (imported.get("bot_token") or "").strip(),
                "telegram_chat_id": str(imported.get("chat_id") or "").strip(),
                "telegram_bot_username": (imported.get("bot_username") or "").strip(),
                "akifactory_path": path or str(
                    next(
                        (
                            c
                            for c in _AKIFACTORY_TELEGRAM_CANDIDATES
                            if c.is_file()
                        ),
                        "",
                    )
                ),
            }
        )

    def save(self, patch: dict[str, Any]) -> dict[str, Any]:
        cfg = self.load()
        for k, v in patch.items():
            if k not in DEFAULTS:
                continue
            if k in ("enabled", "on_batch_done", "on_each_clip", "on_error"):
                cfg[k] = bool(v)
            elif k == "telegram_bot_token":
                # keep existing if UI sent blank / mask
                s = ("" if v is None else str(v)).strip()
                if s and s not in ("••••", "__keep__", "keep"):
                    cfg[k] = s
            elif isinstance(v, str):
                cfg[k] = v.strip()
            else:
                cfg[k] = v
        if not (cfg.get("ntfy_topic") or "").strip():
            cfg["ntfy_topic"] = default_topic()
        server = (cfg.get("ntfy_server") or "https://ntfy.sh").rstrip("/")
        if not server.startswith("http"):
            server = "https://" + server
        cfg["ntfy_server"] = server
        prov = (cfg.get("provider") or "telegram").lower()
        if prov not in ("telegram", "ntfy"):
            prov = "telegram"
        cfg["provider"] = prov
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self._cfg = cfg
        return cfg

    def public(self) -> dict[str, Any]:
        cfg = self.load()
        token = (cfg.get("telegram_bot_token") or "").strip()
        chat = str(cfg.get("telegram_chat_id") or "").strip()
        topic = (cfg.get("ntfy_topic") or "").strip()
        server = (cfg.get("ntfy_server") or "https://ntfy.sh").rstrip("/")
        bot_user = (cfg.get("telegram_bot_username") or "").strip().lstrip("@")
        return {
            "enabled": bool(cfg.get("enabled")),
            "provider": cfg.get("provider") or "telegram",
            "telegram_configured": bool(token and chat),
            "telegram_bot_token_set": bool(token),
            "telegram_bot_token_masked": _mask_token(token),
            "telegram_chat_id": chat,
            "telegram_bot_username": bot_user,
            "telegram_bot_link": f"https://t.me/{bot_user}" if bot_user else "",
            "ntfy_server": server,
            "ntfy_topic": topic,
            "subscribe_url": f"{server}/{topic}" if topic else "",
            "on_batch_done": bool(cfg.get("on_batch_done", True)),
            "on_each_clip": bool(cfg.get("on_each_clip")),
            "on_error": bool(cfg.get("on_error", True)),
            "akifactory_path": cfg.get("akifactory_path") or "",
            "hint": (
                "The AkiFactory Telegram bot messages you when a render finishes. "
                "You can import it from AkiFactory in Settings."
            ),
        }

    async def send(
        self,
        title: str,
        message: str,
        *,
        priority: int = 3,
        tags: Optional[str] = None,
        force: bool = False,
    ) -> dict[str, Any]:
        cfg = self.load()
        if not force and not cfg.get("enabled"):
            return {"ok": False, "detail": "disabled"}
        prov = (cfg.get("provider") or "telegram").lower()
        if prov == "telegram":
            return await self._send_telegram(title, message, force=force)
        return await self._send_ntfy(title, message, priority=priority, tags=tags, force=force)

    async def _send_telegram(
        self, title: str, message: str, *, force: bool = False
    ) -> dict[str, Any]:
        cfg = self.load()
        if not force and not cfg.get("enabled"):
            return {"ok": False, "detail": "disabled"}
        token = (cfg.get("telegram_bot_token") or "").strip()
        chat_id = str(cfg.get("telegram_chat_id") or "").strip()
        if not token:
            return {"ok": False, "detail": "telegram_bot_token is missing"}
        if not chat_id:
            return {"ok": False, "detail": "telegram_chat_id is missing — send /start to the bot"}
        text = f"{(title or 'H3 Studio').strip()}\n\n{(message or '').strip()}".strip()[:3900]
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        try:
            async with httpx.AsyncClient(timeout=15.0) as c:
                r = await c.post(
                    url,
                    json={
                        "chat_id": chat_id,
                        "text": text,
                        "disable_web_page_preview": True,
                    },
                )
            data = r.json() if r.content else {}
            if r.status_code >= 400 or not data.get("ok"):
                desc = (data.get("description") if isinstance(data, dict) else None) or r.text
                return {"ok": False, "detail": str(desc)[:200]}
            return {"ok": True, "detail": "telegram_sent"}
        except Exception as e:
            return {"ok": False, "detail": str(e)[:200]}

    async def _send_telegram_media(
        self,
        path: Path,
        caption: str,
        *,
        kind: str = "video",
        force: bool = False,
        job_id: str = "",
        width: int = 0,
        height: int = 0,
    ) -> dict[str, Any]:
        cfg = self.load()
        if not force and not cfg.get("enabled"):
            return {"ok": False, "detail": "disabled"}
        token = (cfg.get("telegram_bot_token") or "").strip()
        chat_id = str(cfg.get("telegram_chat_id") or "").strip()
        if not token or not chat_id:
            return {"ok": False, "detail": "telegram_not_configured"}
        file_path = Path(path)
        if not file_path.is_file():
            return {"ok": False, "detail": "media_missing"}
        method = "sendPhoto" if kind == "photo" else "sendVideo"
        field = "photo" if kind == "photo" else "video"
        url = f"https://api.telegram.org/bot{token}/{method}"
        cap = (caption or "").strip()[:1000]
        form = {"chat_id": chat_id, "caption": cap}
        mime = "image/jpeg"
        if kind == "video":
            probed_w, probed_h = _video_dimensions(file_path)
            form.update(video_send_form(probed_w or width, probed_h or height, job_id))
            mime = "video/mp4"
        try:
            async with httpx.AsyncClient(timeout=120.0) as c:
                with file_path.open("rb") as fh:
                    r = await c.post(
                        url,
                        data=form,
                        files={field: (file_path.name, fh, mime)},
                    )
            data = r.json() if r.content else {}
            if r.status_code >= 400 or not data.get("ok"):
                desc = (data.get("description") if isinstance(data, dict) else None) or r.text
                return {"ok": False, "detail": str(desc)[:200]}
            return {"ok": True, "detail": f"telegram_{kind}"}
        except Exception as e:
            return {"ok": False, "detail": str(e)[:200]}

    async def _send_ntfy(
        self,
        title: str,
        message: str,
        *,
        priority: int = 3,
        tags: Optional[str] = None,
        force: bool = False,
    ) -> dict[str, Any]:
        cfg = self.load()
        if not force and not cfg.get("enabled"):
            return {"ok": False, "detail": "disabled"}
        topic = (cfg.get("ntfy_topic") or "").strip()
        if not topic:
            return {"ok": False, "detail": "topic_missing"}
        server = (cfg.get("ntfy_server") or "https://ntfy.sh").rstrip("/")
        url = f"{server}/{topic}"
        headers = {
            "Title": (title or "H3 Studio")[:120],
            "Priority": str(max(1, min(5, int(priority)))),
        }
        if tags:
            headers["Tags"] = tags
        try:
            async with httpx.AsyncClient(timeout=12.0) as c:
                r = await c.post(url, content=(message or "").encode("utf-8"), headers=headers)
            if r.status_code >= 400:
                return {"ok": False, "detail": f"http {r.status_code}: {r.text[:160]}"}
            return {"ok": True, "detail": "ntfy_sent"}
        except Exception as e:
            return {"ok": False, "detail": str(e)[:200]}

    async def notify_job_event(
        self, job: dict[str, Any], event: str, *, jobs: Optional[list] = None
    ) -> None:
        """event: done | error — respects settings; batch-complete preferred."""
        cfg = self.load()
        if not cfg.get("enabled"):
            return
        status = (event or "").lower()
        bi = int(job.get("batch_index") or 0)
        bt = int(job.get("batch_total") or 0)
        dur = job.get("duration")
        res = ""
        if job.get("width") and job.get("height"):
            res = f"{job['width']}×{job['height']}"

        if status == "error":
            if not cfg.get("on_error"):
                return
            err = str(job.get("error") or "unknown error")[:180]
            title = "H3 · render failed"
            if bi and bt:
                title = f"H3 · error {bi}/{bt}"
            await self.send(title, err, priority=4, tags="warning,video_camera")
            return

        if status != "done":
            return

        batch_complete = False
        if bi > 0 and bt > 0 and jobs is not None:
            same = [
                j
                for j in jobs
                if int(j.get("batch_total") or 0) == bt
                and int(j.get("batch_index") or 0) > 0
            ]
            if same:
                done_n = sum(1 for j in same if j.get("status") == "done")
                active = sum(
                    1 for j in same if j.get("status") in ("queued", "running")
                )
                batch_complete = done_n >= bt or (done_n > 0 and active == 0 and bi >= bt)

        prod_idle = False
        if jobs is not None:
            prod_idle = not any(
                j.get("status") in ("queued", "running") for j in jobs
            )

        if cfg.get("on_each_clip"):
            title = "H3 · clip ready"
            if job.get("sheet_asset_id"):
                title = f"H3 · sheet · {job.get('sheet_name') or job.get('sheet_kind') or 'ref'}"
            elif bi and bt:
                title = f"H3 · clip {bi}/{bt} ready"
            meta = (f"{res} · {dur} s" if res or dur else "ready").strip(" ·")
            caption = f"{title}\n{meta}".strip()
            sent = {"ok": False}
            if (cfg.get("provider") or "telegram").lower() == "telegram":
                if job.get("sheet_asset_id"):
                    still = Path(job.get("last_frame_path") or "")
                    if still.is_file():
                        sent = await self._send_telegram_media(still, caption, kind="photo")
                else:
                    video = Path(job.get("local_path") or "")
                    if video.is_file():
                        sent = await self._send_telegram_media(
                            video, caption, kind="video", job_id=str(job.get("id") or ""),
                            width=int(job.get("width") or 0), height=int(job.get("height") or 0),
                        )
            if not sent.get("ok"):
                await self.send(title, meta, priority=3, tags="movie_camera")

        if batch_complete and cfg.get("on_batch_done"):
            await self.send(
                f"H3 · series finished ({bt} shots)",
                f"All clips ready"
                + (f" · {res}" if res else "")
                + (f" · {dur} s/clip" if dur else ""),
                priority=4,
                tags="white_check_mark,movie_camera",
            )
            return

        if prod_idle and cfg.get("on_batch_done") and not (bi and bt and bi < bt):
            await self.send(
                "H3 · render finished",
                f"Queue empty"
                + (f" · last clip {res}" if res else "")
                + (f" · {dur} s" if dur else ""),
                priority=4,
                tags="white_check_mark,movie_camera",
            )

    async def _answer_callback(self, token: str, callback_id: str, text: str) -> None:
        if not callback_id:
            return
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await client.post(
                    f"https://api.telegram.org/bot{token}/answerCallbackQuery",
                    json={"callback_query_id": callback_id, "text": (text or "")[:180]},
                )
        except Exception:
            return

    async def _on_quality_callback(self, token: str, callback: dict[str, Any]) -> None:
        cfg = self.load()
        chat = str((((callback.get("message") or {}).get("chat") or {}).get("id")) or "")
        allowed = str(cfg.get("telegram_chat_id") or "").strip()
        callback_id = str(callback.get("id") or "")
        if not allowed or chat != allowed:
            await self._answer_callback(token, callback_id, "Bu sohbet yetkili değil.")
            return
        data = str(callback.get("data") or "")
        action, _, job_id = data.partition(":")
        titles = {"h3m": "H3 · orta", "h3k": "H3 · kalite", "h3q": "H3 · kalite", "h3r": "H3 · yeniden üret"}
        waiting = {
            "h3m": "Orta sürüm sıraya alınıyor…",
            "h3k": "Kaliteli sürüm sıraya alınıyor…",
            "h3q": "Kaliteli sürüm sıraya alınıyor…",
            "h3r": "Aynı ayarla yeniden üretiliyor…",
        }
        if action not in waiting or not job_id or self._quality_handler is None:
            await self._answer_callback(token, callback_id, "Düğme hazır değil.")
            return
        await self._answer_callback(token, callback_id, waiting[action])
        try:
            note = await self._quality_handler(job_id[:36], action)
        except Exception as exc:
            note = str(exc)[:180]
        await self.send(titles[action], str(note or "Sıraya alındı.")[:500], force=True)

    async def poll_callbacks(self) -> None:
        """Listen for the quality button. Message updates stay available for other tools."""
        offset = 0
        while True:
            cfg = self.load()
            token = (cfg.get("telegram_bot_token") or "").strip()
            ready = bool(cfg.get("enabled") and (cfg.get("provider") or "telegram").lower() == "telegram" and token)
            if not ready:
                await asyncio.sleep(5)
                continue
            try:
                async with httpx.AsyncClient(timeout=40.0) as client:
                    response = await client.get(
                        f"https://api.telegram.org/bot{token}/getUpdates",
                        params={"timeout": 25, "offset": offset, "allowed_updates": json.dumps(["callback_query"])},
                    )
                data = response.json() if response.content else {}
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(3)
                continue
            if response.status_code == 409 or not data.get("ok"):
                await asyncio.sleep(3)
                continue
            for update in data.get("result") or []:
                offset = max(offset, int(update.get("update_id") or 0) + 1)
                callback = update.get("callback_query") or {}
                if str(callback.get("data") or "").split(":", 1)[0] in ("h3m", "h3k", "h3r", "h3q"):
                    await self._on_quality_callback(token, callback)
