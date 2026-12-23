"""Worker job execution service connecting runner, result store, and lifecycle."""

import threading

from stratum_worker.models import JobRecord, JobState
from stratum_worker.storage import JobStore, ResultStore, ResultStoreError

from .lifecycle import InvalidJobTransitionError, transition_job
from .runner import InvestigationRunner


class JobExecutionError(Exception):
    """Raised when job execution cannot proceed or fails."""


class JobExecutionService:
    """Executes accepted jobs with durable-write-before-success guarantees.

    Flow: accepted -> running -> runner -> result_store.write -> read verify -> succeeded.
    On failure: accepted/running -> failed (preserving original error context).

    NOTE: Concurrency locking is single-process only via threading.Lock.
    """

    def __init__(
        self,
        job_store: JobStore,
        result_store: ResultStore,
        runner: InvestigationRunner,
    ) -> None:
        self._job_store = job_store
        self._result_store = result_store
        self._runner = runner
        self._locks_guard = threading.Lock()
        self._job_locks: dict[str, threading.Lock] = {}

    def _lock_for(self, job_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._job_locks.get(job_id)
            if lock is None:
                lock = threading.Lock()
                self._job_locks[job_id] = lock
            return lock

    def execute(self, job_id: str) -> JobRecord:
        """Execute an accepted job once and return its updated JobRecord."""
        lock = self._lock_for(job_id)
        with lock:
            current = self._job_store.get(job_id)
            if current.state in (JobState.SUCCEEDED, JobState.FAILED):
                raise InvalidJobTransitionError(
                    f"Job '{job_id}' is already in terminal state '{current.state.value}'"
                )

            if current.state is JobState.ACCEPTED:
                current = transition_job(self._job_store, job_id, JobState.RUNNING)

            try:
                result = self._runner.run(current.request)
            except Exception as exc:
                transition_job(
                    self._job_store,
                    job_id,
                    JobState.FAILED,
                    error_message=f"runner failed: {exc}",
                )
                raise JobExecutionError(
                    f"Execution failed for job '{job_id}': {exc}"
                ) from exc

            try:
                persisted = self._result_store.write(result)
                read_back = self._result_store.read(persisted.result_ref)
                if read_back != result:
                    raise ResultStoreError(
                        f"Read-back verification failed for result_ref '{persisted.result_ref}'"
                    )
            except Exception as exc:
                transition_job(
                    self._job_store,
                    job_id,
                    JobState.FAILED,
                    error_message=f"result persistence failed: {exc}",
                )
                raise JobExecutionError(
                    f"Result persistence failed for job '{job_id}': {exc}"
                ) from exc

            return transition_job(
                self._job_store,
                job_id,
                JobState.SUCCEEDED,
                result_ref=persisted.result_ref,
            )
