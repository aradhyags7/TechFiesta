"""Unit and concurrency tests for stratum_worker foundation."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import unittest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from stratum_worker.consumers import JobAcceptanceService
from stratum_worker.jobs import InvalidJobTransitionError, transition_job
from stratum_worker.models import INTERNAL_JOB_SCHEMA_VERSION, JobRecord, JobState, WorkerJobRequest
from stratum_worker.storage import InMemoryJobStore, JobConflictError, JobStore, JobStoreError
from stratum_worker.validation import JobValidationError, validate_job_payload


def _valid_payload(**overrides: object) -> dict:
    payload: dict = {
        "schema_version": INTERNAL_JOB_SCHEMA_VERSION,
        "job_id": "JOB-001",
        "dataset_id": "synthetic-01",
        "dataset_version": "1.0.0",
        "snapshot_id": "snap-01",
        "configuration": {"mode": "test"},
    }
    payload.update(overrides)
    return payload


class _FailingJobStore(JobStore):
    def __init__(self, fail: bool = True) -> None:
        self.fail = fail
        self._inner = InMemoryJobStore()

    def accept_or_get(self, request: WorkerJobRequest):
        if self.fail:
            raise JobStoreError("simulated storage outage")
        return self._inner.accept_or_get(request)

    def get(self, job_id: str) -> JobRecord:
        if self.fail:
            raise JobStoreError("simulated storage outage")
        return self._inner.get(job_id)

    def save(self, record: JobRecord) -> JobRecord:
        if self.fail:
            raise JobStoreError("simulated storage outage")
        return self._inner.save(record)


class TestWorkerValidation(unittest.TestCase):
    def test_valid_payload_accepted(self) -> None:
        req = validate_job_payload(_valid_payload())
        self.assertEqual(req.job_id, "JOB-001")
        self.assertEqual(req.snapshot_id, "snap-01")

    def test_missing_required_fields_rejected(self) -> None:
        payload = _valid_payload()
        del payload["snapshot_id"]
        with self.assertRaises(JobValidationError) as ctx:
            validate_job_payload(payload)
        self.assertIn("snapshot_id", {e.field for e in ctx.exception.errors})

    def test_unknown_fields_rejected(self) -> None:
        with self.assertRaises(JobValidationError) as ctx:
            validate_job_payload(_valid_payload(extra_field="nope"))
        self.assertIn("extra_field", {e.field for e in ctx.exception.errors})

    def test_invalid_identifiers_and_schema_version_rejected(self) -> None:
        for bad in (
            _valid_payload(schema_version="2.0.0"),
            _valid_payload(job_id=""),
            _valid_payload(dataset_id=""),
            _valid_payload(dataset_version=""),
            _valid_payload(snapshot_id=""),
            _valid_payload(configuration="not-a-dict"),
        ):
            with self.subTest(payload=bad):
                with self.assertRaises(JobValidationError):
                    validate_job_payload(bad)

    def test_non_dict_payload_rejected(self) -> None:
        with self.assertRaises(JobValidationError):
            validate_job_payload(["not", "a", "dict"])


class TestJobAcceptanceAndIdempotency(unittest.TestCase):
    def test_accept_and_identical_retry_deduplicated(self) -> None:
        store = InMemoryJobStore()
        service = JobAcceptanceService(store)

        first = service.submit(_valid_payload())
        second = service.submit(_valid_payload())

        self.assertFalse(first.deduplicated)
        self.assertTrue(second.deduplicated)
        self.assertEqual(first.record.job_id, second.record.job_id)
        self.assertEqual(first.record.state, JobState.ACCEPTED)

    def test_conflicting_payload_for_same_job_id_rejected(self) -> None:
        store = InMemoryJobStore()
        service = JobAcceptanceService(store)

        service.submit(_valid_payload())
        with self.assertRaises(JobConflictError):
            service.submit(_valid_payload(snapshot_id="snap-DIFFERENT"))

    def test_concurrent_duplicate_submissions_accept_once(self) -> None:
        store = InMemoryJobStore()
        service = JobAcceptanceService(store)
        payload = _valid_payload()

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: service.submit(payload), range(16)))

        created_count = sum(1 for r in results if not r.deduplicated)
        dedup_count = sum(1 for r in results if r.deduplicated)
        self.assertEqual(created_count, 1)
        self.assertEqual(dedup_count, 15)


class TestJobLifecycleAndStorageRecovery(unittest.TestCase):
    def test_valid_transitions_and_durable_output_guard(self) -> None:
        store = InMemoryJobStore()
        service = JobAcceptanceService(store)
        service.submit(_valid_payload())

        running = transition_job(store, "JOB-001", JobState.RUNNING)
        self.assertEqual(running.state, JobState.RUNNING)

        # Cannot succeed without durable result_ref.
        with self.assertRaises(InvalidJobTransitionError):
            transition_job(store, "JOB-001", JobState.SUCCEEDED)

        succeeded = transition_job(
            store, "JOB-001", JobState.SUCCEEDED, result_ref="runs/RUN-001"
        )
        self.assertEqual(succeeded.state, JobState.SUCCEEDED)
        self.assertEqual(succeeded.result_ref, "runs/RUN-001")

    def test_invalid_transitions_rejected(self) -> None:
        store = InMemoryJobStore()
        service = JobAcceptanceService(store)
        service.submit(_valid_payload())

        with self.assertRaises(InvalidJobTransitionError):
            transition_job(store, "JOB-001", JobState.SUCCEEDED, result_ref="x")

        transition_job(store, "JOB-001", JobState.FAILED, error_message="boom")
        with self.assertRaises(InvalidJobTransitionError):
            transition_job(store, "JOB-001", JobState.RUNNING)

    def test_storage_failure_and_recovery_on_retry(self) -> None:
        store = _FailingJobStore(fail=True)
        service = JobAcceptanceService(store)

        with self.assertRaises(JobStoreError):
            service.submit(_valid_payload())

        store.fail = False
        recovered = service.submit(_valid_payload())
        self.assertFalse(recovered.deduplicated)
        self.assertEqual(recovered.record.state, JobState.ACCEPTED)


if __name__ == "__main__":
    unittest.main()
