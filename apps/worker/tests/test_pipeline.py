"""Isolated unit tests for the worker investigation pipeline and adapters."""

from __future__ import annotations

import pathlib

import pytest

from stratum_worker.consumers import JobAcceptanceService
from stratum_worker.jobs import JobExecutionError, JobExecutionService
from stratum_worker.models import JobState, WorkerJobRequest
from stratum_worker.pipeline import (
    AFCEEngineAdapter,
    AFCEEngineUnavailableError,
    AFCEOutput,
    DatasetLoader,
    IntelligenceAdapter,
    IntelligenceOutput,
    IntelligenceUnavailableError,
    LineagePersistenceAdapter,
    LoadedSnapshot,
    MLInferenceAdapter,
    PersistenceError,
    PipelineInvestigationRunner,
    SubprocessAFCEAdapter,
    UnavailableIntelligenceAdapter,
)
from stratum_worker.storage import InMemoryJobStore, InMemoryResultStore


class _FakeDatasetLoader(DatasetLoader):
    def load(self, *, dataset_id: str, dataset_version: str, snapshot_id: str) -> LoadedSnapshot:
        return LoadedSnapshot(
            dataset_id=dataset_id,
            dataset_version=dataset_version,
            snapshot_id=snapshot_id,
            as_of="2026-01-14T23:59:59Z",
            currency="USD",
        )


class _FakeMLAdapter(MLInferenceAdapter):
    def infer(self, snapshot: LoadedSnapshot, *, run_id: str) -> dict[str, object]:
        return {"run_id": run_id, "scores": []}


class _FakeAFCEAdapter(AFCEEngineAdapter):
    def run(self, request: dict[str, object], *, snapshot: LoadedSnapshot) -> AFCEOutput:
        return AFCEOutput(
            run_id=str(request["run_id"]),
            dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id,
            currency=snapshot.currency,
            result={"budget_exhausted": False},
            metrics={"explored": 10, "pruned": 3, "elapsed_ms": 5},
            lineage_ring_ids={snapshot.snapshot_id: "ring-1"},
            afce_evidence=({"evidence_id": "ev-1", "transaction_ids": ["tx-1"]},),
            identifier_associations=({"evidence_id": "ev-2", "transaction_ids": ["tx-2"]},),
        )


class _FakeIntelligenceAdapter(IntelligenceAdapter):
    def process(self, afce_output: AFCEOutput, *, snapshot: LoadedSnapshot) -> IntelligenceOutput:
        return IntelligenceOutput()


class _FakePersistenceAdapter(LineagePersistenceAdapter):
    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.calls = 0

    def persist_run(
        self,
        *,
        snapshot: LoadedSnapshot,
        run_id: str,
        ml_output: object,
        afce_output: AFCEOutput,
        intelligence_output: IntelligenceOutput,
    ) -> tuple[str, ...]:
        self.calls += 1
        if self.should_fail:
            raise PersistenceError("disk full")
        return (f"db://runs/{run_id}",)


def _make_request(job_id: str = "job-1") -> WorkerJobRequest:
    return WorkerJobRequest(
        schema_version="1.0.0",
        job_id=job_id,
        dataset_id="ds-1",
        dataset_version="v1",
        snapshot_id="snap-1",
        configuration={"run_id": "run-1"},
    )


def test_pipeline_succeeds_with_persistence_before_success() -> None:
    jobs = InMemoryJobStore()
    results = InMemoryResultStore()
    persistence = _FakePersistenceAdapter()
    runner = PipelineInvestigationRunner(
        dataset_loader=_FakeDatasetLoader(),
        ml_adapter=_FakeMLAdapter(),
        afce_adapter=_FakeAFCEAdapter(),
        intelligence_adapter=_FakeIntelligenceAdapter(),
        persistence_adapter=persistence,
    )
    accept = JobAcceptanceService(jobs)
    accept.submit(_make_request().to_dict())

    executor = JobExecutionService(jobs, results, runner)
    record = executor.execute("job-1")

    assert record.state is JobState.SUCCEEDED
    assert persistence.calls == 1
    assert record.result_ref is not None


def test_subprocess_afce_unavailable_raises_honest_error(tmp_path: pathlib.Path) -> None:
    adapter = SubprocessAFCEAdapter(tmp_path / "missing-stratum-cli.exe")
    snap = LoadedSnapshot("ds-1", "v1", "snap-1", "2026-01-14T23:59:59Z", "USD")
    with pytest.raises(AFCEEngineUnavailableError):
        adapter.run({"run_id": "run-1"}, snapshot=snap)


def test_intelligence_unavailable_raises_honest_error() -> None:
    adapter = UnavailableIntelligenceAdapter()
    snap = LoadedSnapshot("ds-1", "v1", "snap-1", "2026-01-14T23:59:59Z", "USD")
    afce = AFCEOutput("run-1", "ds-1", "snap-1", "USD", {}, {})
    with pytest.raises(IntelligenceUnavailableError):
        adapter.process(afce, snapshot=snap)


def test_persistence_failure_marks_job_failed() -> None:
    jobs = InMemoryJobStore()
    results = InMemoryResultStore()
    persistence = _FakePersistenceAdapter(should_fail=True)
    runner = PipelineInvestigationRunner(
        dataset_loader=_FakeDatasetLoader(),
        ml_adapter=_FakeMLAdapter(),
        afce_adapter=_FakeAFCEAdapter(),
        intelligence_adapter=_FakeIntelligenceAdapter(),
        persistence_adapter=persistence,
    )
    JobAcceptanceService(jobs).submit(_make_request().to_dict())
    executor = JobExecutionService(jobs, results, runner)

    with pytest.raises(JobExecutionError):
        executor.execute("job-1")
    assert jobs.get("job-1").state is JobState.FAILED
