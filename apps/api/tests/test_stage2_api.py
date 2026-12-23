"""Tests for Stage 2 endpoints: GET /events/generations and GET /cases/{id}/audit-events."""

from __future__ import annotations

import pathlib

from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories import LineageRepository
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_api.realtime.event_store import EventStore
from stratum_api.routes.v1 import ReadAPIRouter


def test_event_generations_and_case_audit_events(tmp_path: pathlib.Path) -> None:
    conn = connect(tmp_path / "stage2.db")
    apply_migrations(conn)
    repo = LineageRepository(conn)
    api = ReadAPIRouter(ReadQueryRepository(conn))

    # Empty generations
    st, body = api.dispatch("GET", "/api/v1/events/generations")
    assert st == 200 and body == {"schema_version": "1.0.0", "items": [], "next_cursor": None}

    # Unknown case -> 404 with request_id
    st, err = api.dispatch("GET", "/api/v1/cases/missing/audit-events")
    assert st == 404 and err["code"] == "not_found" and err["request_id"].startswith("req-")

    # Seed dataset, run, case, generations, audit events
    repo.create_dataset("ds-1", "2026-01-01T00:00:00Z")
    repo.create_snapshot("ds-1", "snap-1", "2026-01-14T23:59:59Z", "USD")
    repo.create_run("run-1", "ds-1", "snap-1", "USD", "completed", "2026-01-15T00:00:00Z")
    repo.create_case(
        case_id="case-1",
        dataset_id="ds-1",
        status="open",
        ring_ids=["ring-1"],
        evidence_ids=["ev-1"],
        created_at="2026-01-15T00:00:00Z",
        run_id="run-1",
    )
    store = EventStore(conn)
    g1 = store.create_generation(run_id="run-1")
    g2 = store.create_generation(run_id="run-2")

    st, gens = api.dispatch("GET", "/api/v1/events/generations")
    assert st == 200 and [g["generation"] for g in gens["items"]] == [g1, g2]

    st, filtered = api.dispatch("GET", "/api/v1/events/generations", {"run_id": "run-1"})
    assert st == 200 and [g["generation"] for g in filtered["items"]] == [g1]

    repo.record_feedback(
        feedback_id="fb-1",
        audit_event_id="aud-1",
        case_id="case-1",
        decision="approve",
        authenticated_reviewer_id="analyst-1",
        reviewed_at="2026-01-16T00:00:00Z",
    )
    repo.record_feedback(
        feedback_id="fb-2",
        audit_event_id="aud-2",
        case_id="case-1",
        decision="clear",
        authenticated_reviewer_id="analyst-2",
        reviewed_at="2026-01-17T00:00:00Z",
    )
    st, audits = api.dispatch("GET", "/api/v1/cases/case-1/audit-events")
    assert st == 200
    assert [a["event_id"] for a in audits["items"]] == ["aud-1", "aud-2"]
    assert all(a["schema_version"] == "1.0.0" for a in audits["items"])
    conn.close()
