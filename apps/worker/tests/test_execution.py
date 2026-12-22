"""Unit and concurrency tests for worker execution and result persistence."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import threading
import time
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stratum_worker.consumers import JobAcceptanceService
from stratum_worker.jobs import (
    InvalidJobTransitionError,
    InvestigationRunner,
    JobExecutionError,
    JobExecutionService,
    RunnerExecutionError,
)
from stratum_worker.models import (
    INTERNAL_JOB_SCHEMA_VERSION,
    InvestigationResult,
    JobState,
    PersistedResultRecord,
    WorkerJobRequest,
)
from stratum_worker.storage import (
    InMemoryJobStore,
    InMemoryResultStore,
    ResultStore,
    ResultStoreError,
)


def _payload(job_id: str = "JOB-100", **overrides: object) -> dict:
    data: dict = {
        "schema_version": INTERNAL_JOB_SCHEMA_VERSION,
        "job_id": job_id,
        "dataset_id": "synthetic-01",
        "dataset_version": "1.0.0",
        "snapshot_id": "snap-01",
        "configuration": {},
    }
    data.update(overrides)
    return data


class _FakeRunner(InvestigationRunner):
    """Test-only fake runner. Never used in production code."""

    def __init__(self, *, fail: bool = False, delay: float = 0.0) -> None:
        self.fail = fail
        self.delay = delay
        self.calls: list[WorkerJobRequest] = []
        self._lock = threading.Lock()

    def run(self, request: WorkerJobRequest) -> InvestigationResult:
        with self._lock:
            self.calls.append(request)
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise RunnerExecutionError("simulated runner failure")
        return InvestigationResult(
            job_id=request.job_id,
            run_id=f"RUN-{request.job_id}",
            dataset_id=request.dataset_id,
            dataset_version=request.dataset_version,
            snapshot_id=request.snapshot_id,
            artifact_refs=(f"artifacts/{request.job_id}/out.json",),
            case_id=f"CASE-{request.job_id}",
            execution_metadata={"runner": "fake-test-runner"},
        )


class _FailingResultStore(ResultStore):
    def write(self, result: InvestigationResult) -> PersistedResultRecord:
        raise ResultStoreError("simulated disk full")

    def read(self, result_ref: str) -> InvestigationResult:
        raise ResultStoreError("unreachable")

    def get_by_job_id(self, job_id: str) -> PersistedResultRecord | None:
        return None


class TestJobExecutionService(unittest.TestCase):
    def test_successful_execution_persists_and_verifies_result(self) -> None:
        job_store = InMemoryJobStore()
        result_store = InMemoryResultStore()
        runner = _FakeRunner()
        JobAcceptanceService(job_store).submit(_payload())

        executor = JobExecutionService(job_store, result_store, runner)
        record = executor.execute("JOB-100")

        self.assertEqual(record.state, JobState.SUCCEEDED)
        self.assertIsNotNone(record.result_ref)
        # Verify dataset/version/snapshot propagation and read-back.
        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(runner.calls[0].dataset_id, "synthetic-01")
        self.assertEqual(runner.calls[0].dataset_version, "1.0.0")
        self.assertEqual(runner.calls[0].snapshot_id, "snap-01")

        stored = result_store.read(record.result_ref)
        self.assertEqual(stored.job_id, "JOB-100")
        self.assertEqual(stored.run_id, "RUN-JOB-100")
        self.assertEqual(stored.case_id, "CASE-JOB-100")

    def test_runner_failure_marks_job_failed_without_persisted_result(self) -> None:
        job_store = InMemoryJobStore()
        result_store = InMemoryResultStore()
        runner = _FakeRunner(fail=True)
        JobAcceptanceService(job_store).submit(_payload())

        executor = JobExecutionService(job_store, result_store, runner)
        with self.assertRaises(JobExecutionError) as ctx:
            executor.execute("JOB-100")
        self.assertIn("simulated runner failure", str(ctx.exception))

        record = job_store.get("JOB-100")
        self.assertEqual(record.state, JobState.FAILED)
        self.assertIsNone(record.result_ref)
        self.assertIsNone(result_store.get_by_job_id("JOB-100"))

    def test_result_writer_failure_never_marks_job_succeeded(self) -> None:
        job_store = InMemoryJobStore()
        result_store = _FailingResultStore()
        runner = _FakeRunner()
        JobAcceptanceService(job_store).submit(_payload())

        executor = JobExecutionService(job_store, result_store, runner)
        with self.assertRaises(JobExecutionError) as ctx:
            executor.execute("JOB-100")
        self.assertIn("simulated disk full", str(ctx.exception))

        record = job_store.get("JOB-100")
        self.assertEqual(record.state, JobState.FAILED)
        self.assertIsNone(record.result_ref)

    def test_terminal_job_execution_rejected(self) -> None:
        job_store = InMemoryJobStore()
        result_store = InMemoryResultStore()
        runner = _FakeRunner()
        JobAcceptanceService(job_store).submit(_payload())

        executor = JobExecutionService(job_store, result_store, runner)
        executor.execute("JOB-100")

        with self.assertRaises(InvalidJobTransitionError):
            executor.execute("JOB-100")
        # Runner called only once; no duplicate result created.
        self.assertEqual(len(runner.calls), 1)

    def test_concurrent_duplicate_execution_runs_once(self) -> None:
        job_store = InMemoryJobStore()
        result_store = InMemoryResultStore()
        runner = _FakeRunner(delay=0.05)
        JobAcceptanceService(job_store).submit(_payload())
        executor = JobExecutionService(job_store, result_store, runner)

        def _attempt(_: int) -> str:
            try:
                executor.execute("JOB-100")
                return "executed"
            except InvalidJobTransitionError:
                return "rejected"

        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(_attempt, range(4)))

        self.assertEqual(outcomes.count("executed"), 1)
        self.assertEqual(outcomes.count("rejected"), 3)
        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(job_store.get("JOB-100").state, JobState.SUCCEEDED)


if __name__ == "__main__":
    unittest.main()
