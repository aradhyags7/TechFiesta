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
