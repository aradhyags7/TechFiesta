"""Integration tests for POST /api/v1/cases/{case_id}/feedback."""

from __future__ import annotations

import pathlib

import pytest

from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories import LineageRepository
from stratum_api.middleware.auth import TestAuthProvider
from stratum_api.routes.v1.feedback_api import FeedbackAPIRouter


@pytest.fixture()
def setup(tmp_path: pathlib.Path) -> tuple[FeedbackAPIRouter, LineageRepository]:
    conn = connect(tmp_path / "feedback.db")
    apply_migrations(conn)
    repo = LineageRepository(conn)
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
    return FeedbackAPIRouter(repo, TestAuthProvider()), repo


def test_approve_and_clear_persist_audit_events(
    setup: tuple[FeedbackAPIRouter, LineageRepository],
) -> None:
    api, repo = setup
    status, audit1 = api.submit_feedback(
        case_id="case-1",
        body={"decision": "approve"},
        headers={"X-Test-Reviewer-Id": "analyst-7"},
    )
    assert status == 201
    assert audit1["schema_version"] == "1.0.0"
    assert audit1["actor_id"] == "analyst-7"
    assert audit1["action"] == "feedback.approve"
    assert audit1["timestamp"].endswith("Z")

    status, audit2 = api.submit_feedback(
        case_id="case-1",
        body={"decision": "clear"},
        headers={"X-Test-Reviewer-Id": "analyst-8"},
    )
    assert status == 201 and audit2["action"] == "feedback.clear"

    stored = repo.list_audit_events("case-1")
    assert {e["event_id"] for e in stored} == {audit1["event_id"], audit2["event_id"]}


def test_rejects_unauthenticated_invalid_and_spoofed_requests(
    setup: tuple[FeedbackAPIRouter, LineageRepository],
) -> None:
    api, repo = setup

    status, _ = api.submit_feedback(case_id="case-1", body={"decision": "approve"}, headers={})
    assert status == 401

    status, _ = api.submit_feedback(
        case_id="case-1",
        body={"decision": "approve", "reviewer_id": "spoofed"},
        headers={"X-Test-Reviewer-Id": "analyst-1"},
    )
    assert status == 400

    status, _ = api.submit_feedback(
        case_id="case-1",
        body={"decision": "freeze"},
        headers={"X-Test-Reviewer-Id": "analyst-1"},
    )
    assert status == 400

    status, _ = api.submit_feedback(
        case_id="missing-case",
        body={"decision": "approve"},
        headers={"X-Test-Reviewer-Id": "analyst-1"},
    )
    assert status == 404

    assert repo.list_audit_events("case-1") == []
