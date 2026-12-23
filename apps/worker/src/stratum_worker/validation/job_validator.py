"""Strict validation for internal worker job submissions."""

from dataclasses import dataclass
from typing import Any

from stratum_worker.models import INTERNAL_JOB_SCHEMA_VERSION, WorkerJobRequest

_REQUIRED_FIELDS = frozenset(
    {
        "schema_version",
        "job_id",
        "dataset_id",
        "dataset_version",
        "snapshot_id",
        "configuration",
    }
)
_ALLOWED_FIELDS = _REQUIRED_FIELDS


@dataclass(frozen=True)
class JobValidationErrorDetail:
    field: str
    reason: str


class JobValidationError(ValueError):
    """Raised when a job payload fails internal contract validation."""

    def __init__(self, errors: tuple[JobValidationErrorDetail, ...]) -> None:
        self.errors = errors
        summary = "; ".join(f"{e.field}: {e.reason}" for e in errors)
        super().__init__(f"Invalid job submission: {summary}")


def validate_job_payload(payload: Any) -> WorkerJobRequest:
    """Strictly validate a raw job payload dict and return a WorkerJobRequest."""
    if not isinstance(payload, dict):
        raise JobValidationError(
            (JobValidationErrorDetail("$", "job payload must be a JSON object"),)
        )

    errors: list[JobValidationErrorDetail] = []
    keys = set(payload.keys())
    for missing in sorted(_REQUIRED_FIELDS - keys):
        errors.append(JobValidationErrorDetail(missing, "is required"))
    for extra in sorted(keys - _ALLOWED_FIELDS):
        errors.append(JobValidationErrorDetail(extra, "is not allowed"))

    if "schema_version" in payload:
        sv = payload["schema_version"]
        if not isinstance(sv, str) or sv != INTERNAL_JOB_SCHEMA_VERSION:
            errors.append(
                JobValidationErrorDetail(
                    "schema_version", f"must equal '{INTERNAL_JOB_SCHEMA_VERSION}'"
                )
            )

    for id_field in ("job_id", "dataset_id", "dataset_version", "snapshot_id"):
        if id_field in payload:
            val = payload[id_field]
            if not isinstance(val, str) or len(val) < 1:
                errors.append(
                    JobValidationErrorDetail(id_field, "must be a non-empty string")
                )

    if "configuration" in payload:
        if not isinstance(payload["configuration"], dict):
            errors.append(
                JobValidationErrorDetail("configuration", "must be a JSON object")
            )

    if errors:
        raise JobValidationError(tuple(errors))

    return WorkerJobRequest(
        schema_version=payload["schema_version"],
        job_id=payload["job_id"],
        dataset_id=payload["dataset_id"],
        dataset_version=payload["dataset_version"],
        snapshot_id=payload["snapshot_id"],
        configuration=dict(payload["configuration"]),
    )
