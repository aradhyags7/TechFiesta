"""Job acceptance interface separating validation/dedup from execution."""

from typing import Any

from stratum_worker.models import JobAcceptanceResult
from stratum_worker.storage import JobStore
from stratum_worker.validation import validate_job_payload


class JobAcceptanceService:
    """Validates incoming jobs and accepts them idempotently via job_id."""

    def __init__(self, store: JobStore) -> None:
        self._store = store

    def submit(self, payload: Any) -> JobAcceptanceResult:
        """Validate a raw job payload and accept or deduplicate by job_id."""
        request = validate_job_payload(payload)
        return self._store.accept_or_get(request)
