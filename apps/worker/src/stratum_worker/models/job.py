"""Internal provisional worker job models and execution states.

No authoritative shared job schema currently exists under contracts/schemas/v1/.
These models are internal to stratum_worker and must be coordinated via contracts/
before becoming a public cross-service contract.
"""

from dataclasses import dataclass, field
from enum import Enum
import hashlib
import json
from typing import Any

INTERNAL_JOB_SCHEMA_VERSION = "1.0.0"


class JobState(str, Enum):
    """Provisional internal worker job lifecycle states."""

    ACCEPTED = "accepted"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass(frozen=True)
class WorkerJobRequest:
    """Internal representation of a background investigation job submission."""

    schema_version: str
    job_id: str
    dataset_id: str
    dataset_version: str
    snapshot_id: str
    configuration: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "job_id": self.job_id,
            "dataset_id": self.dataset_id,
            "dataset_version": self.dataset_version,
            "snapshot_id": self.snapshot_id,
            "configuration": self.configuration,
        }

    def payload_digest(self) -> str:
        """Return deterministic SHA-256 hex digest of the canonical job payload."""
        canonical = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper()


@dataclass(frozen=True)
class JobRecord:
    """Tracked job state and idempotency metadata stored in a JobStore."""

    job_id: str
    request: WorkerJobRequest
    payload_sha256: str
    state: JobState
    result_ref: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class JobAcceptanceResult:
    """Outcome of submitting a job to the acceptance service."""

    record: JobRecord
    deduplicated: bool
