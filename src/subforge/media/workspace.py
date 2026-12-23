from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from subforge.utils.paths import ensure_dir, safe_stem


@dataclass(frozen=True)
class JobWorkspace:
    root: Path
    audio_dir: Path
    work_dir: Path
    logs_dir: Path


def create_job_workspace(
    base_dir: Path, input_path: Path, *, job_id: str | None = None
) -> JobWorkspace:
    job_key = job_id or uuid.uuid4().hex[:12]
    stem = safe_stem(input_path.name)
    root = ensure_dir(base_dir / "jobs" / f"{stem}-{job_key}")
    audio_dir = ensure_dir(root / "audio")
    work_dir = ensure_dir(root / "work")
    logs_dir = ensure_dir(root / "logs")
    return JobWorkspace(root=root, audio_dir=audio_dir, work_dir=work_dir, logs_dir=logs_dir)
