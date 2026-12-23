"""Integration test: PipelineInvestigationRunner + SQLiteLineagePersistenceAdapter."""

from __future__ import annotations

import pathlib
import sqlite3

from stratum_worker.models import WorkerJobRequest
from stratum_worker.pipeline import (
    AFCEEngineAdapter,
    AFCEOutput,
    DatasetLoader,
    IntelligenceAdapter,
    IntelligenceOutput,
    LoadedSnapshot,
    MLInferenceAdapter,
    PipelineInvestigationRunner,
    SQLiteLineagePersistenceAdapter,
)

_MIGRATION_001 = (
    pathlib.Path(__file__).resolve().parents[2]
    / "api"
    / "migrations"
    / "001_initial_lineage_schema.sql"
)


class _SnapLoader(DatasetLoader):
    def load(self, *, dataset_id: str, dataset_version: str, snapshot_id: str) -> LoadedSnapshot:
        return LoadedSnapshot(dataset_id, dataset_version, snapshot_id, "2026-01-14T23:59:59Z", "USD")


class _StubML(MLInferenceAdapter):
    def infer(self, snapshot: LoadedSnapshot, *, run_id: str) -> dict[str, object]:
        return {"run_id": run_id}


class _StubAFCE(AFCEEngineAdapter):
    def run(self, request: dict[str, object], *, snapshot: LoadedSnapshot) -> AFCEOutput:
        return AFCEOutput(
            run_id=str(request["run_id"]),
            dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id,
            currency=snapshot.currency,
            result={"allocation_ids": ["a1"], "evidence_ids": ["ev-1"], "budget_exhausted": False},
            metrics={"explored": 25, "pruned": 5, "elapsed_ms": 9},
            lineage_ring_ids={snapshot.snapshot_id: "ring-1"},
            afce_evidence=({"evidence_id": "ev-1", "transaction_ids": ["tx-1"], "observed_at": "2026-01-14T23:59:59Z"},),
            identifier_associations=({"evidence_id": "ev-2", "transaction_ids": ["tx-2"], "observed_at": "2026-01-14T23:59:59Z"},),
        )


class _StubIntel(IntelligenceAdapter):
    def process(self, afce_output: AFCEOutput, *, snapshot: LoadedSnapshot) -> IntelligenceOutput:
        return IntelligenceOutput(
            roles=({"account_id": "acct-1", "ring_id": "ring-1", "snapshot_id": snapshot.snapshot_id, "role": "collector", "confidence": 0.9},),
            bystander_assessments=({"account_id": "acct-2", "evidence_ids": ["ev-1"], "exposure_minor": 500, "currency": "USD", "review_required": True},),
        )


def test_runner_persists_afce_evidence_and_intelligence_lineage(tmp_path: pathlib.Path) -> None:
    conn = sqlite3.connect(str(tmp_path / "lineage.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(_MIGRATION_001.read_text(encoding="utf-8"))

    runner = PipelineInvestigationRunner(
        dataset_loader=_SnapLoader(),
        ml_adapter=_StubML(),
        afce_adapter=_StubAFCE(),
        intelligence_adapter=_StubIntel(),
        persistence_adapter=SQLiteLineagePersistenceAdapter(conn),
    )
    req = WorkerJobRequest(
        schema_version="1.0.0",
        job_id="job-1",
        dataset_id="ds-1",
        dataset_version="v1",
        snapshot_id="snap-1",
        configuration={"run_id": "run-1"},
    )
    result = runner.run(req)
    assert result.artifact_refs == ("sqlite://runs/run-1",)

    assert conn.execute("SELECT COUNT(*) FROM afce_results WHERE run_id='run-1'").fetchone()[0] == 1
    assert conn.execute("SELECT explored FROM search_metrics WHERE run_id='run-1'").fetchone()[0] == 25
    assert conn.execute("SELECT COUNT(*) FROM evidence_records WHERE run_id='run-1'").fetchone()[0] == 2
    assert conn.execute("SELECT role FROM account_roles WHERE run_id='run-1'").fetchone()[0] == "collector"
    assert conn.execute("SELECT exposure_minor FROM bystander_assessments WHERE run_id='run-1'").fetchone()[0] == 500
    conn.close()
