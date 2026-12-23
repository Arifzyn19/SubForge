from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from subforge.domain.enums import JobStatus, StageName, StageStatus


class JobRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    input_path: str
    input_fingerprint: str
    status: JobStatus
    config_json: str
    output_dir: str
    error: str | None = None
    created_at: str
    updated_at: str


class StageRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    job_id: str
    stage: StageName
    status: StageStatus
    attempt: int = Field(ge=0)
    started_at: str | None = None
    completed_at: str | None = None
    error: str | None = None


class ArtifactRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: int
    job_id: str
    stage: StageName
    path: str
    kind: str
    size_bytes: int = Field(ge=0)
    sha256: str
    created_at: str
