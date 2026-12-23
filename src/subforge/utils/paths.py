from __future__ import annotations

import re
from pathlib import Path

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_stem(name: str, *, default: str = "input", max_len: int = 80) -> str:
    """Return a filesystem-safe stem for workspace naming."""
    stem = Path(name).stem or default
    cleaned = _SAFE_NAME_RE.sub("-", stem).strip("-._")
    if not cleaned:
        cleaned = default
    return cleaned[:max_len]


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path
