from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from subforge.domain.enums import JobStatus, StageName, StageStatus
from subforge.domain.errors import JobError
from subforge.persistence.sqlite import SQLiteStore

PIPELINE = (StageName.PROBE, StageName.EXTRACT, StageName.ASR, StageName.TRANSLATE, StageName.EXPORT)


def _job(store: SQLiteStore, tmp_path: Path, *, stages=PIPELINE):
    media = tmp_path / "media.mkv"
    media.write_bytes(b"video input")
    return store.create_job(
        media,
        input_fingerprint=hashlib.sha256(media.read_bytes()).hexdigest(),
        config={"target_language": "id"},
        output_dir=tmp_path / "output",
        job_id="job-1",
        stages=stages,
    )


def test_job_and_stage_state_persist_across_store_instances(tmp_path: Path) -> None:
    db_path = tmp_path / "state.sqlite3"
    store = SQLiteStore(db_path)
    job = _job(store, tmp_path)
    assert job.status == JobStatus.QUEUED
    assert [stage.status for stage in store.list_stages(job.id)] == [
        StageStatus.PENDING
    ] * len(PIPELINE)

    store.start_stage(job.id, StageName.PROBE)
    store.complete_stage(job.id, StageName.PROBE)
    reopened = SQLiteStore(db_path)
    assert reopened.get_job(job.id).status == JobStatus.RUNNING
    assert reopened.list_stages(job.id)[0].status == StageStatus.COMPLETED


def test_stage_order_and_transitions_are_enforced(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "state.sqlite3")
    job = _job(store, tmp_path)
    with pytest.raises(JobError, match="Previous stages"):
        store.start_stage(job.id, StageName.ASR)
    store.start_stage(job.id, StageName.PROBE)
    with pytest.raises(JobError, match="not running"):
        store.complete_stage(job.id, StageName.EXTRACT)
    store.fail_stage(job.id, StageName.PROBE, "probe failed")
    assert store.get_job(job.id).status == JobStatus.FAILED
    with pytest.raises(JobError, match="failed"):
        store.start_stage(job.id, StageName.PROBE)
    retried = store.start_stage(job.id, StageName.PROBE, retry_failed=True)
    assert retried.attempt == 2
    store.complete_stage(job.id, StageName.PROBE)


def test_skip_stages_then_finish_job(tmp_path: Path) -> None:
    stages = (StageName.PROBE, StageName.VAD, StageName.ASR)
    store = SQLiteStore(tmp_path / "state.sqlite3")
    job = _job(store, tmp_path, stages=stages)
    store.start_stage(job.id, StageName.PROBE)
    store.complete_stage(job.id, StageName.PROBE)
    store.skip_stage(job.id, StageName.VAD)
    store.start_stage(job.id, StageName.ASR)
    store.complete_stage(job.id, StageName.ASR)
    assert store.get_job(job.id).status == JobStatus.COMPLETED


def test_artifact_registry_persists_size_and_digest(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "state.sqlite3")
    job = _job(store, tmp_path, stages=(StageName.PROBE,))
    artifact = tmp_path / "probe.json"
    artifact.write_text('{"duration_ms":123}', encoding="utf-8")
    record = store.register_artifact(job.id, StageName.PROBE, artifact, kind="probe-json")
    assert record.size_bytes == artifact.stat().st_size
    assert record.sha256 == hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert store.list_artifacts(job.id, stage=StageName.PROBE) == [record]


def test_artifact_must_belong_to_registered_stage(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "state.sqlite3")
    job = _job(store, tmp_path, stages=(StageName.PROBE,))
    artifact = tmp_path / "x.txt"
    artifact.write_text("x", encoding="utf-8")
    with pytest.raises(JobError, match="Could not register artifact"):
        store.register_artifact(job.id, StageName.ASR, artifact, kind="text")


def test_running_jobs_recover_as_interrupted_and_retry(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "state.sqlite3")
    job = _job(store, tmp_path, stages=(StageName.PROBE, StageName.ASR))
    store.start_stage(job.id, StageName.PROBE)
    assert store.recover_interrupted() == 1
    assert store.get_job(job.id).status == JobStatus.INTERRUPTED
    stage = store.list_stages(job.id)[0]
    assert stage.status == StageStatus.FAILED
    assert stage.error == "Process interrupted"
    retry = store.start_stage(job.id, StageName.PROBE, retry_failed=True)
    assert retry.attempt == 2


def test_cancel_marks_running_stage_and_job_cancelled(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "state.sqlite3")
    job = _job(store, tmp_path, stages=(StageName.PROBE,))
    store.start_stage(job.id, StageName.PROBE)
    store.cancel_job(job.id)
    assert store.get_job(job.id).status == JobStatus.CANCELLED
    assert store.list_stages(job.id)[0].status == StageStatus.CANCELLED
    with pytest.raises(JobError, match="cannot be cancelled"):
        store.cancel_job(job.id)


def test_duplicate_jobs_and_invalid_limits_rejected(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "state.sqlite3")
    job = _job(store, tmp_path)
    with pytest.raises(JobError, match="Could not create job"):
        _job(store, tmp_path)
    assert store.list_jobs(limit=1) == [job]
    with pytest.raises(ValueError, match="limit"):
        store.list_jobs(limit=0)


def test_fingerprint_file_detects_content_change(tmp_path: Path) -> None:
    media = tmp_path / "media.bin"
    media.write_bytes(b"first")
    first = SQLiteStore.fingerprint_file(media)
    media.write_bytes(b"second")
    assert SQLiteStore.fingerprint_file(media) != first


def test_empty_pipeline_rejected(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "state.sqlite3")
    media = tmp_path / "input"
    media.write_bytes(b"x")
    with pytest.raises(ValueError, match="at least one stage"):
        store.create_job(
            media,
            input_fingerprint="fingerprint",
            config={},
            output_dir=tmp_path,
            stages=(),
        )
