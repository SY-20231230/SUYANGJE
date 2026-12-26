"""EvidenceSanitizer: bounded, normalized text with secret-shaped values removed."""

import re

MAX_TEXT = 600
_SECRET_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*",  # JWT
        r"\b(?:sk|pk|ghp|gho|ghs|xox[abpr])[-_][\w-]{12,}",
        r"\bgithub_pat_\w{20,}",
        r"\bAKIA[0-9A-Z]{16}\b",
        r"\bbearer\s+[\w.~+/-]{8,}=*",
        r"\b(?:set-)?cookie\s*:\s*\S+",
        r"\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|token)\b\s*[=:]\s*[\"']?[^\s\"',;]{4,}",
        r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b",  # e-mail: Claude Code adds account info to its context
        r"\bSYNTHETIC-SECRET-[\w-]+",  # marker used by the tests
    )
]
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def contains_secret(text: str) -> bool:
    return any(p.search(text) for p in _SECRET_PATTERNS)


def sanitize(text: str, limit: int = MAX_TEXT) -> str:
    text = _CONTROL.sub(" ", text)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[MASKED]", text)
    return text if len(text) <= limit else text[: limit - 1] + "…"
