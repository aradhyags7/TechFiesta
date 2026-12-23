"""Tests for H-017: GET /api/v1/cases/{case_id}/report."""

from __future__ import annotations

import json
import pathlib

import pytest

from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories import LineageRepository
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_api.routes.v1 import ReadAPIRouter

_REPORT_SCHEMA = (
    pathlib.Path(__file__).resolve().parents[3]
    / "contracts"
    / "schemas"
    / "v1"
    / "investigation"
    / "report.schema.json"
)


def test_case_report_complete_partial_and_missing(tmp_path: pathlib.Path) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(_REPORT_SCHEMA.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())

    conn = connect(tmp_path / "h017.db")
    apply_migrations(conn)
    repo = LineageRepository(conn)
    api = ReadAPIRouter(ReadQueryRepository(conn))

    # Unknown case -> 404
    st, err = api.dispatch("GET", "/api/v1/cases/unknown/report")
    assert st == 404 and err["request_id"].startswith("req-")

    repo.create_dataset("ds-1", "2026-01-01T00:00:00Z")
    repo.create_snapshot("ds-1", "snap-1", "2026-01-14T23:59:59Z", "USD")
    repo.create_run("run-1", "ds-1", "snap-1", "USD", "completed", "2026-01-15T00:00:00Z")

    # Partial case (no run attached)
    repo.create_case(
        case_id="case-partial",
        dataset_id="ds-1",
        status="open",
        ring_ids=[],
        evidence_ids=[],
        created_at="2026-01-15T00:00:00Z",
        run_id=None,
    )
    st, partial = api.dispatch("GET", "/api/v1/cases/case-partial/report")
    assert st == 200
    validator.validate(partial)
    assert "no AFCE run attached" in partial["summary"]

    # Complete case with AFCE + metrics + audit
    repo.create_case(
        case_id="case-full",
        dataset_id="ds-1",
        status="open",
        ring_ids=["ring-1"],
        evidence_ids=["ev-1"],
        created_at="2026-01-15T00:00:00Z",
        run_id="run-1",
    )
    repo.insert_afce_result(
        run_id="run-1",
        dataset_id="ds-1",
        snapshot_id="snap-1",
        currency="USD",
        allocation_ids=["a1"],
        evidence_ids=["ev-2"],
        budget_exhausted=False,
        lineage_ring_ids={"snap-1": "ring-1"},
    )
    repo.insert_search_metrics(
        run_id="run-1", dataset_id="ds-1", snapshot_id="snap-1", currency="USD",
        explored=42, pruned=7, elapsed_ms=3,
    )
    repo.record_feedback(
        feedback_id="fb-1",
        audit_event_id="aud-1",
        case_id="case-full",
        decision="approve",
        authenticated_reviewer_id="analyst-1",
        reviewed_at="2026-01-16T00:00:00Z",
    )
    st, full = api.dispatch("GET", "/api/v1/cases/case-full/report")
    assert st == 200
    validator.validate(full)
    assert full["evidence_ids"] == ["ev-1", "ev-2"]
    assert "explored=42" in full["summary"]
    assert "audit_events=1" in full["summary"]
    conn.close()
