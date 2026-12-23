"""Result persistence abstraction and thread-safe in-memory implementation."""

from abc import ABC, abstractmethod
import threading

from stratum_worker.models import InvestigationResult, PersistedResultRecord


class ResultStoreError(Exception):
    """Base error raised by ResultStore implementations."""


class ResultConflictError(ResultStoreError):
    """Raised when attempting to overwrite an unrelated existing result."""


class ResultStore(ABC):
    """Replaceable durable result-writer interface."""

    @abstractmethod
    def write(self, result: InvestigationResult) -> PersistedResultRecord:
        """Persist result and return a stable result_ref.

        Must never overwrite an unrelated existing result.
        """

    @abstractmethod
    def read(self, result_ref: str) -> InvestigationResult:
        """Read back a previously persisted result by result_ref."""

    @abstractmethod
    def get_by_job_id(self, job_id: str) -> PersistedResultRecord | None:
        """Return an existing persisted result for job_id, if present."""


class InMemoryResultStore(ResultStore):
    """Thread-safe single-process in-memory ResultStore for local development/tests.

    NOTE: Does NOT provide durable cross-process or distributed storage guarantees.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_ref: dict[str, PersistedResultRecord] = {}
        self._ref_by_job: dict[str, str] = {}

    def write(self, result: InvestigationResult) -> PersistedResultRecord:
        result_ref = f"results/{result.job_id}/{result.run_id}"
        with self._lock:
            existing_ref = self._ref_by_job.get(result.job_id)
            if existing_ref is not None:
                if existing_ref != result_ref:
                    raise ResultConflictError(
                        f"job_id '{result.job_id}' already has persisted result '{existing_ref}'"
                    )
                return self._by_ref[existing_ref]

            if result_ref in self._by_ref:
                raise ResultConflictError(
                    f"result_ref '{result_ref}' already exists for another job"
                )

            persisted = PersistedResultRecord(result_ref=result_ref, result=result)
            self._by_ref[result_ref] = persisted
            self._ref_by_job[result.job_id] = result_ref
            return persisted

    def read(self, result_ref: str) -> InvestigationResult:
        with self._lock:
            persisted = self._by_ref.get(result_ref)
            if persisted is None:
                raise ResultStoreError(f"result_ref '{result_ref}' not found")
            return persisted.result

    def get_by_job_id(self, job_id: str) -> PersistedResultRecord | None:
        with self._lock:
            ref = self._ref_by_job.get(job_id)
            return self._by_ref[ref] if ref is not None else None
