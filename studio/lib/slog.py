"""H3 Studio diagnostics logger — file + console, easy to tail when queue breaks."""
from __future__ import annotations

import logging
import re
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Optional

# Pinokio aborts Start when a shell prints "error:" (case-insensitive).
# Exception names such as ConnectError: match that rule and close Studio.
_PINOKIO_ABORT = re.compile(r"error:", re.IGNORECASE)

_LOG_FMT = "%(asctime)s | %(levelname)-5s | %(message)s"
_LOG_DATE = "%Y-%m-%d %H:%M:%S"
_LOG_DIR: Optional[Path] = None
_READY = False
_logger = logging.getLogger("h3.studio")


def pinokio_safe(text: str) -> str:
    """Rewrite the token Pinokio treats as a fatal shell event."""
    return _PINOKIO_ABORT.sub(lambda match: match.group(0)[:-1] + ".", text)


class _ConsoleFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return pinokio_safe(super().format(record))


class _ConsoleFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not getattr(record, "h3_file_only", False)


def setup(log_dir: Path, *, level: int = logging.INFO) -> Path:
    """Idempotent setup. Returns log directory."""
    global _LOG_DIR, _READY
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    _LOG_DIR = log_dir

    if _READY:
        return log_dir

    _logger.setLevel(level)
    _logger.handlers.clear()
    _logger.propagate = False

    fmt = logging.Formatter(fmt=_LOG_FMT, datefmt=_LOG_DATE)

    main = RotatingFileHandler(
        log_dir / "studio.log",
        maxBytes=2_000_000,
        backupCount=8,
        encoding="utf-8",
    )
    main.setFormatter(fmt)
    main.setLevel(level)

    # Always-overwrite "latest" convenience pointer (same stream as studio.log tail)
    latest = logging.FileHandler(log_dir / "latest.log", mode="a", encoding="utf-8")
    latest.setFormatter(fmt)
    latest.setLevel(level)

    err = RotatingFileHandler(
        log_dir / "errors.log",
        maxBytes=1_000_000,
        backupCount=4,
        encoding="utf-8",
    )
    err.setFormatter(fmt)
    err.setLevel(logging.WARNING)

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(_ConsoleFormatter(fmt=_LOG_FMT, datefmt=_LOG_DATE))
    console.addFilter(_ConsoleFilter())
    console.setLevel(level)

    _logger.addHandler(main)
    _logger.addHandler(latest)
    _logger.addHandler(err)
    _logger.addHandler(console)
    _READY = True
    _logger.info("log system ready → %s", log_dir)
    return log_dir


def log_dir() -> Optional[Path]:
    return _LOG_DIR


def _fmt(msg: str, **ctx: Any) -> str:
    if not ctx:
        return msg
    bits = []
    for k, v in ctx.items():
        if v is None:
            continue
        s = str(v)
        if len(s) > 160:
            s = s[:157] + "…"
        bits.append(f"{k}={s}")
    return f"{msg} | {' '.join(bits)}" if bits else msg


def info(msg: str, **ctx: Any) -> None:
    _logger.info(_fmt(msg, **ctx))


def warn(msg: str, **ctx: Any) -> None:
    _logger.warning(_fmt(msg, **ctx))


def error(msg: str, **ctx: Any) -> None:
    _logger.error(_fmt(msg, **ctx))


def exception(msg: str, exc: BaseException | None = None, **ctx: Any) -> None:
    # console=False keeps the traceback in the log files and off the Pinokio terminal.
    file_only = not bool(ctx.pop("console", True))
    extra = {"h3_file_only": True} if file_only else None
    if exc is not None:
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        _logger.error("%s\n%s", _fmt(msg, **ctx), tb.rstrip(), extra=extra)
    else:
        _logger.exception(_fmt(msg, **ctx), extra=extra)


def job_line(job: dict, msg: str, **ctx: Any) -> str:
    ctx = {
        "job": str(job.get("id") or "")[:8],
        "batch": (
            f"{job.get('batch_index')}/{job.get('batch_total')}"
            if job.get("batch_index")
            else None
        ),
        "mode": job.get("mode"),
        "status": job.get("status"),
        **ctx,
    }
    return _fmt(msg, **ctx)


def info_job(job: dict, msg: str, **ctx: Any) -> None:
    _logger.info(job_line(job, msg, **ctx))


def warn_job(job: dict, msg: str, **ctx: Any) -> None:
    _logger.warning(job_line(job, msg, **ctx))


def error_job(job: dict, msg: str, **ctx: Any) -> None:
    _logger.error(job_line(job, msg, **ctx))


def tail(path: Path, lines: int = 200) -> str:
    if not path.exists():
        return ""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return f"(unreadable: {e})"
    parts = text.splitlines()
    if lines > 0:
        parts = parts[-lines:]
    return "\n".join(parts)
