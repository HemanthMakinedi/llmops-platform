"""Structured JSON logging configuration with secret scrubbing."""

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from app.core.security import sanitize_mapping, scrub_secrets


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line structured JSON objects."""

    _RESERVED_ATTRS = frozenset(logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys())

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": scrub_secrets(record.getMessage()),
        }

        extra_fields = {
            key: val
            for key, val in record.__dict__.items()
            if key not in self._RESERVED_ATTRS and not key.startswith("_")
        }
        if extra_fields:
            payload["context"] = sanitize_mapping(extra_fields)

        if record.exc_info:
            payload["exception"] = scrub_secrets(self.formatException(record.exc_info))

        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    """Configure root application logging to emit structured JSON to stdout."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    for noisy in ("uvicorn.access", "sqlalchemy.engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
