"""Structured JSON logging with request IDs and secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone

from app.core.config import settings

SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "authorization",
    "cookie",
    "set-cookie",
    "token",
    "access_token",
    "csrf_token",
    "api_key",
    "openai_api_key",
    "otp",
    "code",
    "jwt_secret",
    "delivery_webhook_secret",
    "signature",
}

_PATTERNS = [
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+"), r"\1[redacted]"),
    (re.compile(r"(?i)(api[_-]?key[\"'=:\s]+)[^\s,\"'}]+"), r"\1[redacted]"),
    (re.compile(r"\b\d{6}\b(?=\s*\"?[,}]?)"), "[otp-redacted]"),
]


def redact(value):
    if isinstance(value, dict):
        return {
            k: ("[redacted]" if k.lower() in SENSITIVE_KEYS else redact(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        out = value
        for pattern, repl in _PATTERNS:
            out = pattern.sub(repl, out)
        return out
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
        }
        for key in ("request_id", "customer_id", "method", "path", "status", "duration_ms"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = redact(
                logging.Formatter().formatException(record.exc_info)
            )
        return json.dumps(payload, default=str)


def configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())
    for noisy in ("uvicorn.access", "httpx", "httpcore", "sentence_transformers"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
