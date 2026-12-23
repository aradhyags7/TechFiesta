"""Internal provisional investigation result models.

No authoritative shared result schema exists yet under contracts/schemas/v1/.
These models are internal to stratum_worker and must be coordinated via contracts/
before becoming a public cross-service contract.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class InvestigationResult:
    """Internal outcome returned by an InvestigationRunner."""

    job_id: str
    run_id: str
    dataset_id: str
    dataset_version: str
    snapshot_id: str
    artifact_refs: tuple[str, ...] = field(default_factory=tuple)
    case_id: str | None = None
    execution_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PersistedResultRecord:
    """Stored result paired with its stable result reference."""

    result_ref: str
    result: InvestigationResult
