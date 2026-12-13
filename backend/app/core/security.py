"""Secret scrubbing and recursive payload redaction utilities."""

import re
from typing import Any, Mapping

REDACTED_VALUE = "[REDACTED]"

_SENSITIVE_KEY_FRAGMENTS = (
    "api_key",
    "apikey",
    "x-api-key",
    "x_api_key",
    "authorization",
    "secret",
    "password",
    "passwd",
    "credential",
    "access_token",
    "refresh_token",
    "private_key",
    "client_secret",
    "auth_token",
    "bearer",
    "cookie",
    "session_token",
)

_NON_SECRET_TOKEN_KEYS = frozenset(
    {
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "prompt_tokens",
        "completion_tokens",
        "max_tokens",
    }
)

_SECRET_PATTERNS = (
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"\b(sk-(?:proj-|ant-)?[A-Za-z0-9_\-]{10,})"),
    re.compile(r"\b(AIza[0-9A-Za-z_\-]{20,})\b"),
    re.compile(r"\b((?:ghp|gho|ghu|ghs|ghr)_[0-9A-Za-z]{20,}|github_pat_[0-9A-Za-z_]{20,})\b"),
    re.compile(r"\b(AKIA[0-9A-Z]{16})\b"),
    re.compile(r"\b(xox[baprs]-[0-9A-Za-z\-]{10,})\b"),
    re.compile(
        r"\b(api_key|apikey|password|passwd|pwd|token|access_token|refresh_token|secret|client_secret|authorization)\s*([:=])\s*(['\"]?)([^\s,'\";&]+)\3",
        re.IGNORECASE,
    ),
)


def _is_sensitive_key(key: str) -> bool:
    lowered = str(key).lower().strip()
    if lowered in _NON_SECRET_TOKEN_KEYS:
        return False
    if lowered == "token" or lowered.endswith("_token") or lowered.startswith("token_"):
        return True
    if lowered == "pwd" or lowered.endswith("_pwd"):
        return True
    return any(fragment in lowered for fragment in _SENSITIVE_KEY_FRAGMENTS)


def scrub_secrets(text: str) -> str:
    """Mask common credential patterns and inline secret assignments inside free-form text."""
    cleaned = text
    cleaned = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", cleaned)
    cleaned = _SECRET_PATTERNS[1].sub("[REDACTED_KEY]", cleaned)
    cleaned = _SECRET_PATTERNS[2].sub("[REDACTED_KEY]", cleaned)
    cleaned = _SECRET_PATTERNS[3].sub("[REDACTED_TOKEN]", cleaned)
    cleaned = _SECRET_PATTERNS[4].sub("[REDACTED_KEY]", cleaned)
    cleaned = _SECRET_PATTERNS[5].sub("[REDACTED_TOKEN]", cleaned)
    cleaned = _SECRET_PATTERNS[6].sub(r"\1\2\3[REDACTED]\3", cleaned)
    return cleaned


def sanitize_value(value: Any) -> Any:
    """Recursively scrub secrets across mappings, lists, tuples, sets, and strings."""
    if isinstance(value, Mapping):
        return sanitize_mapping(value)
    if isinstance(value, list):
        return [sanitize_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(sanitize_value(item) for item in value)
    if isinstance(value, set):
        return {sanitize_value(item) for item in value}
    if isinstance(value, str):
        return scrub_secrets(value)
    return value


def sanitize_mapping(data: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively mask sensitive keys in dictionaries and nested collections."""
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        if _is_sensitive_key(str(key)):
            sanitized[key] = REDACTED_VALUE
        else:
            sanitized[key] = sanitize_value(value)
    return sanitized


def apply_redaction(content: str | None, should_redact: bool) -> str | None:
    """Optionally redact prompt or response text while scrubbing any embedded secrets."""
    if content is None:
        return None
    if should_redact:
        return REDACTED_VALUE
    return scrub_secrets(content)
