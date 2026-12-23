"""Job-state storage abstraction and thread-safe in-memory implementation."""

from abc import ABC, abstractmethod
import threading

from stratum_worker.models import JobAcceptanceResult, JobRecord, JobState, WorkerJobRequest


class JobStoreError(Exception):
    """Base error raised by JobStore implementations."""


class JobConflictError(JobStoreError):
    """Raised when a job_id is reused with a different payload digest."""


class JobNotFoundError(JobStoreError):
    """Raised when a referenced job_id does not exist in storage."""


class JobStore(ABC):
    """Replaceable persistence interface for worker job records and idempotency."""

    @abstractmethod
    def accept_or_get(self, request: WorkerJobRequest) -> JobAcceptanceResult:
        """Atomically store a new job or return the existing one for an identical retry.

        Raises JobConflictError if job_id already exists with a different payload.
        """

    @abstractmethod
    def get(self, job_id: str) -> JobRecord:
        """Return the JobRecord for job_id or raise JobNotFoundError."""

    @abstractmethod
    def save(self, record: JobRecord) -> JobRecord:
        """Persist an updated JobRecord."""


class InMemoryJobStore(JobStore):
    """Thread-safe single-process in-memory JobStore for development and tests.

    NOTE: Provides thread safety within a single Python process only.
    Does NOT provide cross-process or distributed idempotency guarantees.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[str, JobRecord] = {}

    def accept_or_get(self, request: WorkerJobRequest) -> JobAcceptanceResult:
        digest = request.payload_digest()
        with self._lock:
            existing = self._records.get(request.job_id)
            if existing is not None:
                if existing.payload_sha256 != digest:
                    raise JobConflictError(
                        f"job_id '{request.job_id}' already exists with a different payload"
                    )
                return JobAcceptanceResult(record=existing, deduplicated=True)

            record = JobRecord(
                job_id=request.job_id,
                request=request,
                payload_sha256=digest,
                state=JobState.ACCEPTED,
            )
            self._records[request.job_id] = record
            return JobAcceptanceResult(record=record, deduplicated=False)

    def get(self, job_id: str) -> JobRecord:
        with self._lock:
            record = self._records.get(job_id)
            if record is None:
                raise JobNotFoundError(f"job_id '{job_id}' not found")
            return record

    def save(self, record: JobRecord) -> JobRecord:
        with self._lock:
            self._records[record.job_id] = record
            return record
