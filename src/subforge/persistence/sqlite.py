from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

from subforge.domain.enums import JobStatus, StageName, StageStatus
from subforge.domain.errors import JobError
from subforge.persistence.models import ArtifactRecord, JobRecord, StageRecord

_STAGES = tuple(StageName)


class _ClosingConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class SQLiteStore:
    """Small local job store; each operation gets its own SQLite connection."""

    def __init__(self, path: Path) -> None:
        self.path = path.expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.path,
            timeout=30,
            isolation_level=None,
            factory=_ClosingConnection,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        return connection

    def _initialize(self) -> None:
        with self._connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    input_path TEXT NOT NULL,
                    input_fingerprint TEXT NOT NULL,
                    status TEXT NOT NULL,
                    config_json TEXT NOT NULL,
                    output_dir TEXT NOT NULL,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS stages (
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    stage TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempt INTEGER NOT NULL DEFAULT 0,
                    started_at TEXT,
                    completed_at TEXT,
                    error TEXT,
                    PRIMARY KEY (job_id, stage)
                );
                CREATE TABLE IF NOT EXISTS artifacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    stage TEXT NOT NULL,
                    path TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (job_id, stage) REFERENCES stages(job_id, stage)
                );
                CREATE INDEX IF NOT EXISTS artifacts_job_stage_idx
                    ON artifacts(job_id, stage);
                """
            )

    @staticmethod
    def fingerprint_file(path: Path) -> str:
        path = path.expanduser().resolve(strict=True)
        if not path.is_file():
            raise JobError(f"Input is not a regular file: {path}")
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def create_job(
        self,
        input_path: Path,
        *,
        input_fingerprint: str,
        config: dict[str, object],
        output_dir: Path,
        job_id: str | None = None,
        stages: tuple[StageName, ...] = _STAGES,
    ) -> JobRecord:
        if not input_fingerprint:
            raise ValueError("input_fingerprint must not be empty")
        if len(set(stages)) != len(stages):
            raise ValueError("stages must be unique")
        if not stages:
            raise ValueError("at least one stage is required")
        job_id = job_id or uuid.uuid4().hex
        now = _now()
        config_json = json.dumps(config, ensure_ascii=False, sort_keys=True)
        try:
            with self._connect() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "INSERT INTO jobs VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?)",
                    (
                        job_id,
                        str(input_path.expanduser().resolve()),
                        input_fingerprint,
                        JobStatus.QUEUED.value,
                        config_json,
                        str(output_dir.expanduser().resolve()),
                        now,
                        now,
                    ),
                )
                db.executemany(
                    "INSERT INTO stages(job_id, stage, status) VALUES (?, ?, ?)",
                    [(job_id, stage.value, StageStatus.PENDING.value) for stage in stages],
                )
                db.commit()
        except sqlite3.IntegrityError as e:
            raise JobError(f"Could not create job: {e}") from e
        record = self.get_job(job_id)
        if record is None:  # defensive; committed row should be readable
            raise JobError(f"Created job {job_id} could not be read")
        return record

    def get_job(self, job_id: str) -> JobRecord | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return JobRecord.model_validate(dict(row)) if row else None

    def list_jobs(self, *, limit: int = 100) -> list[JobRecord]:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC, id LIMIT ?", (limit,)
            ).fetchall()
        return [JobRecord.model_validate(dict(row)) for row in rows]

    def list_reusable_job(self, input_fingerprint: str, config_json: str) -> JobRecord | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM jobs WHERE input_fingerprint=? AND config_json=? "
                "AND status=? ORDER BY created_at DESC LIMIT 1",
                (input_fingerprint, config_json, JobStatus.COMPLETED.value),
            ).fetchone()
        return JobRecord.model_validate(dict(row)) if row else None

    def artifacts_are_valid(self, job_id: str) -> bool:
        completed_stages = {
            stage.stage
            for stage in self.list_stages(job_id)
            if stage.status in {StageStatus.COMPLETED, StageStatus.SKIPPED}
        }
        artifacts = [
            artifact
            for artifact in self.list_artifacts(job_id)
            if artifact.stage in completed_stages
        ]
        for artifact in artifacts:
            path = Path(artifact.path)
            try:
                if not path.is_file() or path.stat().st_size != artifact.size_bytes:
                    return False
                if self.fingerprint_file(path) != artifact.sha256:
                    return False
            except OSError:
                return False
        return True

    def find_resumable_job(
        self, input_fingerprint: str, config_json: str
    ) -> JobRecord | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM jobs WHERE input_fingerprint=? AND config_json=? "
                "AND status IN (?, ?) ORDER BY created_at DESC LIMIT 1",
                (
                    input_fingerprint,
                    config_json,
                    JobStatus.FAILED.value,
                    JobStatus.INTERRUPTED.value,
                ),
            ).fetchone()
        return JobRecord.model_validate(dict(row)) if row else None

    def resume_job(self, job_id: str) -> None:
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
            if job is None or job["status"] not in {
                JobStatus.FAILED.value,
                JobStatus.INTERRUPTED.value,
            }:
                raise JobError(f"Job {job_id} is missing or not resumable")
            failed = db.execute(
                "SELECT COUNT(*) FROM stages WHERE job_id=? AND status=?",
                (job_id, StageStatus.FAILED.value),
            ).fetchone()[0]
            if failed != 1:
                raise JobError("Resume requires exactly one failed stage")
            db.execute(
                "UPDATE stages SET status=?, started_at=NULL, completed_at=NULL, error=NULL "
                "WHERE job_id=? AND status=?",
                (StageStatus.PENDING.value, job_id, StageStatus.CANCELLED.value),
            )
            db.execute(
                "UPDATE jobs SET status=?, error=NULL, updated_at=? WHERE id=?",
                (JobStatus.QUEUED.value, now, job_id),
            )
            db.commit()

    def claim_job(self, job_id: str) -> None:
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute(
                "UPDATE jobs SET status=?, error=NULL, updated_at=? WHERE id=? AND status=?",
                (JobStatus.RUNNING.value, now, job_id, JobStatus.QUEUED.value),
            )
            if cur.rowcount != 1:
                raise JobError(f"Job {job_id} is missing or already claimed")
            db.commit()

    def list_stages(self, job_id: str) -> list[StageRecord]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT * FROM stages WHERE job_id = ? ORDER BY rowid", (job_id,)
            ).fetchall()
        return [StageRecord.model_validate(dict(row)) for row in rows]

    def start_stage(
        self,
        job_id: str,
        stage: StageName,
        *,
        retry_failed: bool = False,
        resume: bool = False,
    ) -> StageRecord:
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if job is None:
                raise JobError(f"Unknown job: {job_id}")
            allowed_job_statuses = {JobStatus.QUEUED.value, JobStatus.RUNNING.value}
            if retry_failed:
                allowed_job_statuses.update(
                    {JobStatus.FAILED.value, JobStatus.INTERRUPTED.value}
                )
            if resume:
                allowed_job_statuses.add(JobStatus.RUNNING.value)
            if job["status"] not in allowed_job_statuses:
                raise JobError(f"Cannot start stage for job in {job['status']} state")
            rows = db.execute(
                "SELECT stage, status FROM stages WHERE job_id = ? ORDER BY rowid", (job_id,)
            ).fetchall()
            target_index = next(
                (i for i, row in enumerate(rows) if row["stage"] == stage.value), None
            )
            if target_index is None:
                raise JobError(f"Stage {stage.value} is not registered for job {job_id}")
            if any(row["status"] not in {StageStatus.COMPLETED.value, StageStatus.SKIPPED.value}
                   for row in rows[:target_index]):
                raise JobError(f"Previous stages must complete before {stage.value}")
            current = rows[target_index]["status"]
            allowed = {StageStatus.PENDING.value}
            if retry_failed:
                allowed.add(StageStatus.FAILED.value)
            if resume:
                allowed.add(StageStatus.FAILED.value)
            if current not in allowed:
                raise JobError(f"Cannot start {stage.value} stage from {current}")
            db.execute(
                "UPDATE stages SET status=?, attempt=attempt+1, started_at=?, "
                "completed_at=NULL, error=NULL WHERE job_id=? AND stage=?",
                (StageStatus.RUNNING.value, now, job_id, stage.value),
            )
            db.execute(
                "UPDATE jobs SET status=?, error=NULL, updated_at=? WHERE id=?",
                (JobStatus.RUNNING.value, now, job_id),
            )
            db.commit()
        return next(record for record in self.list_stages(job_id) if record.stage == stage)

    def skip_stage(self, job_id: str, stage: StageName) -> StageRecord:
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
            if job is None or job["status"] not in {
                JobStatus.QUEUED.value,
                JobStatus.RUNNING.value,
            }:
                raise JobError(f"Job {job_id} cannot skip stages in its current state")
            rows = db.execute(
                "SELECT stage, status FROM stages WHERE job_id=? ORDER BY rowid", (job_id,)
            ).fetchall()
            target_index = next(
                (i for i, row in enumerate(rows) if row["stage"] == stage.value), None
            )
            if target_index is None:
                raise JobError(f"Stage {stage.value} is not registered for job {job_id}")
            if any(
                row["status"] not in {StageStatus.COMPLETED.value, StageStatus.SKIPPED.value}
                for row in rows[:target_index]
            ):
                raise JobError(f"Previous stages must complete before {stage.value}")
            if rows[target_index]["status"] != StageStatus.PENDING.value:
                raise JobError(
                    f"Cannot skip {stage.value} stage from {rows[target_index]['status']}"
                )
            db.execute(
                "UPDATE stages SET status=?, completed_at=? WHERE job_id=? AND stage=?",
                (StageStatus.SKIPPED.value, now, job_id, stage.value),
            )
            unfinished = db.execute(
                "SELECT COUNT(*) FROM stages WHERE job_id=? AND status NOT IN (?, ?)",
                (job_id, StageStatus.COMPLETED.value, StageStatus.SKIPPED.value),
            ).fetchone()[0]
            if unfinished == 0:
                db.execute(
                    "UPDATE jobs SET status=?, updated_at=? WHERE id=?",
                    (JobStatus.COMPLETED.value, now, job_id),
                )
            db.commit()
        return next(record for record in self.list_stages(job_id) if record.stage == stage)

    def complete_stage(self, job_id: str, stage: StageName) -> StageRecord:
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute(
                "UPDATE stages SET status=?, completed_at=?, error=NULL "
                "WHERE job_id=? AND stage=? AND status=?",
                (StageStatus.COMPLETED.value, now, job_id, stage.value, StageStatus.RUNNING.value),
            )
            if cur.rowcount != 1:
                raise JobError(f"Stage {stage.value} is not running for job {job_id}")
            pending = db.execute(
                "SELECT COUNT(*) FROM stages WHERE job_id=? AND status NOT IN (?, ?)",
                (job_id, StageStatus.COMPLETED.value, StageStatus.SKIPPED.value),
            ).fetchone()[0]
            db.execute(
                "UPDATE jobs SET status=?, updated_at=? WHERE id=?",
                (
                    JobStatus.COMPLETED.value if pending == 0 else JobStatus.RUNNING.value,
                    now,
                    job_id,
                ),
            )
            db.commit()
        return next(record for record in self.list_stages(job_id) if record.stage == stage)

    def fail_stage(self, job_id: str, stage: StageName, error: str) -> None:
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute(
                "UPDATE stages SET status=?, completed_at=?, error=? "
                "WHERE job_id=? AND stage=? AND status=?",
                (
                    StageStatus.FAILED.value,
                    now,
                    error,
                    job_id,
                    stage.value,
                    StageStatus.RUNNING.value,
                ),
            )
            if cur.rowcount != 1:
                raise JobError(f"Stage {stage.value} is not running for job {job_id}")
            db.execute(
                "UPDATE jobs SET status=?, error=?, updated_at=? WHERE id=?",
                (JobStatus.FAILED.value, error, now, job_id),
            )
            db.commit()

    def cancel_job(self, job_id: str) -> None:
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cur = db.execute(
                "UPDATE jobs SET status=?, updated_at=? WHERE id=? AND status IN (?, ?)",
                (
                    JobStatus.CANCELLED.value,
                    now,
                    job_id,
                    JobStatus.QUEUED.value,
                    JobStatus.RUNNING.value,
                ),
            )
            if cur.rowcount != 1:
                raise JobError(f"Job {job_id} is missing or cannot be cancelled")
            db.execute(
                "UPDATE stages SET status=?, completed_at=? WHERE job_id=? AND status IN (?, ?)",
                (
                    StageStatus.CANCELLED.value,
                    now,
                    job_id,
                    StageStatus.RUNNING.value,
                    StageStatus.PENDING.value,
                ),
            )
            db.commit()

    def recover_interrupted(self) -> int:
        """Mark jobs left running after process death; caller may retry failed stages."""
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT id FROM jobs WHERE status=?", (JobStatus.RUNNING.value,)
            ).fetchall()
            job_ids = [row["id"] for row in rows]
            db.execute(
                "UPDATE stages SET status=?, completed_at=?, error=? WHERE status=? AND job_id IN "
                "(SELECT id FROM jobs WHERE status=?)",
                (
                    StageStatus.FAILED.value,
                    now,
                    "Process interrupted",
                    StageStatus.RUNNING.value,
                    JobStatus.RUNNING.value,
                ),
            )
            db.execute(
                "UPDATE jobs SET status=?, error=?, updated_at=? WHERE status=?",
                (
                    JobStatus.INTERRUPTED.value,
                    "Process interrupted; retry the failed stage to resume",
                    now,
                    JobStatus.RUNNING.value,
                ),
            )
            db.commit()
        return len(job_ids)

    def register_artifact(
        self, job_id: str, stage: StageName, path: Path, *, kind: str
    ) -> ArtifactRecord:
        try:
            path = path.expanduser().resolve(strict=True)
        except OSError as e:
            raise JobError(f"Artifact path is unavailable: {e}") from e
        if not path.is_file():
            raise JobError(f"Artifact is not a regular file: {path}")
        digest = hashlib.sha256()
        with path.open("rb") as artifact_file:
            for block in iter(lambda: artifact_file.read(1024 * 1024), b""):
                digest.update(block)
        created_at = _now()
        try:
            with self._connect() as db:
                cur = db.execute(
                    "INSERT INTO artifacts(job_id, stage, path, kind, size_bytes, sha256, "
                    "created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        job_id,
                        stage.value,
                        str(path),
                        kind,
                        path.stat().st_size,
                        digest.hexdigest(),
                        created_at,
                    ),
                )
                row = db.execute("SELECT * FROM artifacts WHERE id=?", (cur.lastrowid,)).fetchone()
        except sqlite3.IntegrityError as e:
            raise JobError(f"Could not register artifact: {e}") from e
        return ArtifactRecord.model_validate(dict(row))

    def list_artifacts(
        self, job_id: str, *, stage: StageName | None = None
    ) -> list[ArtifactRecord]:
        query = "SELECT * FROM artifacts WHERE job_id = ?"
        params: tuple[object, ...] = (job_id,)
        if stage is not None:
            query += " AND stage = ?"
            params += (stage.value,)
        query += " ORDER BY id"
        with self._connect() as db:
            rows = db.execute(query, params).fetchall()
        return [ArtifactRecord.model_validate(dict(row)) for row in rows]
