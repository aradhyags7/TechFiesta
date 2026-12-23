"""Isolated unit tests for Stage 1 StratumIntelligenceAdapter (Spectra + Aegis)."""

from __future__ import annotations

import json
import pathlib

import pytest

from stratum_worker.pipeline import (
    AFCEOutput,
    IntelligenceProcessingError,
    LoadedSnapshot,
    StratumIntelligenceAdapter,
)

_FIXTURES = (
    pathlib.Path(__file__).resolve().parents[3]
    / "packages"
    / "intelligence"
    / "tests"
    / "fixtures"
)


def test_missing_or_invalid_spectra_payload_raises() -> None:
    pytest.importorskip("jsonschema")
    pytest.importorskip("stratum_intelligence")

    adapter = StratumIntelligenceAdapter()
    snap = LoadedSnapshot(
        dataset_id="ds-1",
        dataset_version="v1",
        snapshot_id="snap-01",
        as_of="2026-01-01T10:00:00Z",
        currency="USD",
        payload={"incomplete": True},
    )
    afce = AFCEOutput("run-1", "ds-1", "snap-01", "USD", {}, {})
    with pytest.raises(IntelligenceProcessingError, match="missing required Spectra keys"):
        adapter.process(afce, snapshot=snap)


def test_spectra_and_aegis_stage1_execution() -> None:
    pytest.importorskip("jsonschema")
    pytest.importorskip("rfc3339_validator")
    pytest.importorskip("stratum_intelligence")

    spectra_fixture = json.loads((_FIXTURES / "spectra-aegis-inputs.json").read_text(encoding="utf-8"))
    evidence_fixture = json.loads((_FIXTURES / "aegis-evidence.json").read_text(encoding="utf-8"))

    snap = LoadedSnapshot(
        dataset_id="synthetic-02",
        dataset_version="v1",
        snapshot_id=spectra_fixture["snapshot"]["snapshot_id"],
        as_of=spectra_fixture["snapshot"]["as_of"],
        currency="USD",
        payload=spectra_fixture,
    )
    afce = AFCEOutput(
        run_id="run-01",
        dataset_id="synthetic-02",
        snapshot_id=snap.snapshot_id,
        currency="USD",
        result={},
        metrics={},
        afce_evidence=tuple(evidence_fixture),
    )

    out = StratumIntelligenceAdapter().process(afce, snapshot=snap)
    assert len(out.roles) > 0
    assert len(out.bystander_assessments) > 0
    assert out.operations == ()
    assert out.network_links == ()
    assert out.timelines == ()
    assert all(r["schema_version"] == "1.0.0" for r in out.roles)
    assert all(b["review_required"] is True for b in out.bystander_assessments)


def test_build_spectra_payload_maps_all_seven_keys() -> None:
    from stratum_worker.pipeline import build_spectra_payload

    snap = LoadedSnapshot(
        dataset_id="ds-1",
        dataset_version="v1",
        snapshot_id="S1",
        as_of="2026-01-01T10:00:00Z",
        currency="USD",
        payload={
            "batch": [{"transaction_id": "TX-1"}],
            "manifest": {"snapshot": {"snapshot_id": "S1"}, "graph": {"graph_id": "G1"}},
        },
    )
    afce_req = {"run_id": "R1"}
    afce_cfg = {"candidate": {"ring_id": "C1"}}
    afce_out = AFCEOutput(
        run_id="R1",
        dataset_id="ds-1",
        snapshot_id="S1",
        currency="USD",
        result={"run_id": "R1", "budget_exhausted": False},
        metrics={"explored": 1, "pruned": 0, "elapsed_ms": 0},
        allocations=({"allocation_id": "A1"},),
    )
    built = build_spectra_payload(
        snapshot=snap, afce_request=afce_req, afce_config=afce_cfg, afce_output=afce_out
    )
    assert set(built.keys()) == {
        "candidate_ring",
        "snapshot",
        "graph",
        "transactions",
        "requests",
        "results",
        "allocations",
    }
    assert built["allocations"] == [{"allocation_id": "A1"}]
    assert built["requests"] == [{"run_id": "R1"}]
    assert built["results"] == [{"run_id": "R1", "budget_exhausted": False}]
