"""Structured rotating-file + console logging with secret redaction."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler

from app.config import resolve_logs_dir

_KEY_VALUE_SECRET = re.compile(
    r"(?i)\b(api[_-]?key|authorization|password|secret)\b\s*[:=]\s*([^\s,;]+)"
)
_BEARER_TOKEN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*")
_GOOGLE_API_KEY = re.compile(r"AIza[0-9A-Za-z\-_]{20,}")
_GENERIC_TOKEN = re.compile(r"(?i)\b(sk-|xox[baprs]-)[A-Za-z0-9\-_]{10,}")
_EMAIL = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)

_CONFIGURED = False


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        # Bearer tokens first so "authorization: Bearer <token>" is fully scrubbed.
        message = _BEARER_TOKEN.sub("Bearer ***REDACTED***", message)
        message = _KEY_VALUE_SECRET.sub(r"\1=***REDACTED***", message)
        message = _GOOGLE_API_KEY.sub("***REDACTED***", message)
        message = _GENERIC_TOKEN.sub("***REDACTED***", message)
        # Avoid leaking resume contact emails if they appear in log messages.
        if "resume" in message.lower() or "profile" in message.lower():
            message = _EMAIL.sub("***EMAIL***", message)
        return message


def configure_logging(level: int = logging.INFO) -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return

    logs_dir = resolve_logs_dir()
    log_path = logs_dir / "application.log"
    formatter = RedactingFormatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    console.setLevel(level)
    root.addHandler(console)

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=2 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)
    root.addHandler(file_handler)

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.INFO)

    _CONFIGURED = True
    logging.getLogger(__name__).info("Logging configured at %s", log_path)
