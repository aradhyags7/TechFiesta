"""Integration test: PipelineInvestigationRunner + SQLiteLineagePersistenceAdapter."""

from __future__ import annotations

import json
import pathlib
import sqlite3
from dataclasses import replace

import pytest

from stratum_worker.models import WorkerJobRequest
from stratum_worker.pipeline import (
    AFCEEngineAdapter,
    AFCEOutput,
    IntelligenceAdapter,
    IntelligenceOutput,
    LoadedSnapshot,
    PersistenceError,
    PipelineInvestigationRunner,
    SQLiteLineagePersistenceAdapter,
)

_MIGRATIONS = (
    pathlib.Path(__file__).resolve().parents[2]
    / "api"
    / "migrations"
)


class _StubAFCE(AFCEEngineAdapter):
    def run(self, request: dict[str, object], *, snapshot: LoadedSnapshot) -> AFCEOutput:
        return AFCEOutput(
            run_id=str(request["run_id"]),
            dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id,
            currency=snapshot.currency,
            allocations=({"schema_version": "1.0.0", "allocation_id": "a1",
                          "run_id": request["run_id"], "transaction_id": "tx-1",
                          "currency": "USD", "amount_minor": 500},),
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


@pytest.fixture
def conn(tmp_path: pathlib.Path):
    conn = sqlite3.connect(str(tmp_path / "lineage.db"))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    for migration in sorted(_MIGRATIONS.glob("*.sql")):
        conn.executescript(migration.read_text(encoding="utf-8"))

    try:
        yield conn
    finally:
        conn.close()


def test_runner_persists_afce_evidence_and_intelligence_lineage(conn, seeded_loader, seeded_ml) -> None:
    runner = PipelineInvestigationRunner(
        dataset_loader=seeded_loader,
        ml_adapter=seeded_ml,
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
    assert runner.run(req).artifact_refs == result.artifact_refs

    assert conn.execute("SELECT COUNT(*) FROM afce_results WHERE run_id='run-1'").fetchone()[0] == 1
    assert conn.execute("SELECT explored FROM search_metrics WHERE run_id='run-1'").fetchone()[0] == 25
    assert conn.execute("SELECT COUNT(*) FROM evidence_records WHERE run_id='run-1'").fetchone()[0] == 2
    assert conn.execute("SELECT role FROM account_roles WHERE run_id='run-1'").fetchone()[0] == "collector"
    assert conn.execute("SELECT exposure_minor FROM bystander_assessments WHERE run_id='run-1'").fetchone()[0] == 500
    row, = conn.execute("SELECT * FROM afce_allocations WHERE run_id='run-1'")
    assert row["transaction_id"] == "tx-1"
    assert row["observed_minor"] == 1200
    assert row["attributed_minor"] == 500
    assert json.loads(row["allocation_json"])["amount_minor"] == 500


@pytest.mark.parametrize("change", [
    {"transaction_id": "missing"},
    {"run_id": "stale"},
    {"currency": "INR"},
    {"amount_minor": 1201},
    {"amount_minor": -1},
    {"amount_minor": 1.5},
])
def test_invalid_allocation_rolls_back_entire_run(conn, seeded_loader, change):
    snapshot = seeded_loader.load.return_value
    output = _StubAFCE().run({"run_id": "run-1"}, snapshot=snapshot)
    output.allocations[0].update(change)
    with pytest.raises(PersistenceError, match="allocation|Allocation"):
        SQLiteLineagePersistenceAdapter(conn).persist_run(
            snapshot=snapshot, run_id="run-1", ml_output=None,
            afce_output=output, intelligence_output=IntelligenceOutput(),
        )
    assert conn.execute("SELECT COUNT(*) FROM investigation_runs").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM afce_allocations").fetchone()[0] == 0


def test_allocations_share_the_source_transaction_capacity(conn, seeded_loader):
    snapshot = seeded_loader.load.return_value
    output = _StubAFCE().run({"run_id": "run-1"}, snapshot=snapshot)
    first, = output.allocations
    second = dict(first, allocation_id="a2", amount_minor=701)
    output = replace(output, allocations=(first, second),
                     result=dict(output.result, allocation_ids=["a1", "a2"]))
    with pytest.raises(PersistenceError, match="exceeded allocation capacity"):
        SQLiteLineagePersistenceAdapter(conn).persist_run(
            snapshot=snapshot, run_id="run-1", ml_output=None,
            afce_output=output, intelligence_output=IntelligenceOutput(),
        )
