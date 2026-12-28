"""Tests for STRATUM SQLite lineage database, migrations, and repository."""

from __future__ import annotations

import pytest

from stratum_api.database import (
    ConflictError,
    DuplicateRecordError,
    NotFoundError,
    apply_migrations,
    connect,
)
from stratum_api.database.repositories import LineageRepository


@pytest.fixture()
def repo() -> LineageRepository:
    conn = connect(":memory:")
    applied = apply_migrations(conn)
    assert applied == [
        "001_initial_lineage_schema",
        "002_worker_jobs_and_results",
        "003_event_log_and_generations",
        "004_transactions",
        "005_afce_allocations",
        "006_intelligence_artifacts",
        "007_emergence_timestamps",
        "008_transaction_snapshot_id",
        "009_bystander_reviews",
    ]
    # Idempotent re-run
    assert apply_migrations(conn) == []
    repository = LineageRepository(conn)
    repository.create_dataset("ds-1", "2026-01-01T00:00:00Z")
    repository.create_snapshot("ds-1", "snap-1", "2026-01-14T23:59:59Z", "USD")
    repository.create_run("run-1", "ds-1", "snap-1", "USD", "completed", "2026-01-15T00:00:00Z")
    return repository


def test_reused_account_ids_isolated_by_dataset(repo: LineageRepository) -> None:
    repo.create_dataset("ds-2", "2026-01-01T00:00:00Z")
    repo.create_snapshot("ds-2", "snap-1", "2026-01-14T23:59:59Z", "USD")
    repo.create_run("run-2", "ds-2", "snap-1", "USD", "completed", "2026-01-15T00:00:00Z")

    repo.insert_risk_score(
        score_id="score-ds1-a1",
        dataset_id="ds-1",
        snapshot_id="snap-1",
        run_id="run-1",
        currency="USD",
        account_id="acct-1",
        model_version="m1",
        score=0.0,
        as_of="2026-01-14T23:59:59Z",
    )
    repo.insert_risk_score(
        score_id="score-ds2-a1",
        dataset_id="ds-2",
        snapshot_id="snap-1",
        run_id="run-2",
        currency="USD",
        account_id="acct-1",
        model_version="m1",
        score=0.9,
        as_of="2026-01-14T23:59:59Z",
    )

    s1 = repo.get_risk_score_at(dataset_id="ds-1", account_id="acct-1", as_of="2026-01-14T23:59:59Z")
    s2 = repo.get_risk_score_at(dataset_id="ds-2", account_id="acct-1", as_of="2026-01-14T23:59:59Z")
    missing = repo.get_risk_score_at(dataset_id="ds-1", account_id="acct-missing", as_of="2026-01-14T23:59:59Z")

    assert s1 is not None and s1["score"] == 0.0
    assert s2 is not None and s2["score"] == 0.9
    assert missing is None


def test_historical_risk_scores_and_conflicts(repo: LineageRepository) -> None:
    repo.create_snapshot("ds-1", "snap-2", "2026-01-21T23:59:59Z", "USD")
    repo.create_run("run-2", "ds-1", "snap-2", "USD", "completed", "2026-01-22T00:00:00Z")

    repo.insert_risk_score(
        score_id="score-1",
        dataset_id="ds-1",
        snapshot_id="snap-1",
        run_id="run-1",
        currency="USD",
        account_id="acct-1",
        model_version="m1",
        score=0.2,
        as_of="2026-01-14T23:59:59Z",
    )
    repo.insert_risk_score(
        score_id="score-2",
        dataset_id="ds-1",
        snapshot_id="snap-2",
        run_id="run-2",
        currency="USD",
        account_id="acct-1",
        model_version="m1",
        score=0.8,
        as_of="2026-01-21T23:59:59Z",
    )

    history = repo.list_risk_score_history(dataset_id="ds-1", account_id="acct-1")
    assert [r["score_id"] for r in history] == ["score-2", "score-1"]

    with pytest.raises(DuplicateRecordError):
        repo.insert_risk_score(
            score_id="score-1",
            dataset_id="ds-1",
            snapshot_id="snap-1",
            run_id="run-1",
            currency="USD",
            account_id="acct-1",
            model_version="m1",
            score=0.2,
            as_of="2026-01-14T23:59:59Z",
        )

    with pytest.raises(ConflictError):
        repo.insert_risk_score(
            score_id="score-1",
            dataset_id="ds-1",
            snapshot_id="snap-1",
            run_id="run-1",
            currency="USD",
            account_id="acct-1",
            model_version="m1",
            score=0.99,
            as_of="2026-01-14T23:59:59Z",
        )


def test_afce_metrics_and_separate_evidence_sources(repo: LineageRepository) -> None:
    repo.insert_afce_result(
        run_id="run-1",
        dataset_id="ds-1",
        snapshot_id="snap-1",
        currency="USD",
        allocation_ids=["alloc-1"],
        evidence_ids=["ev-1"],
        budget_exhausted=False,
        lineage_ring_ids={"snap-1": "ring-1"},
    )
    repo.insert_search_metrics(
        run_id="run-1",
        dataset_id="ds-1",
        snapshot_id="snap-1",
        currency="USD",
        explored=120,
        pruned=45,
        elapsed_ms=17,
    )
    metrics = repo.get_search_metrics("run-1")
    assert metrics is not None and metrics["explored"] == 120 and metrics["pruned"] == 45

    repo.insert_evidence(
        dataset_id="ds-1",
        snapshot_id="snap-1",
        run_id="run-1",
        currency="USD",
        evidence_source="afce_evidence",
        evidence_id="ev-1",
        transaction_ids=["tx-1"],
        observed_at="2026-01-14T23:59:59Z",
    )
    repo.insert_evidence(
        dataset_id="ds-1",
        snapshot_id="snap-1",
        run_id="run-1",
        currency="USD",
        evidence_source="identifier_associations",
        evidence_id="ev-1",
        transaction_ids=["tx-2"],
        observed_at="2026-01-14T23:59:59Z",
    )
    afce = repo.list_evidence(
        dataset_id="ds-1", snapshot_id="snap-1", run_id="run-1", evidence_source="afce_evidence"
    )
    links = repo.list_evidence(
        dataset_id="ds-1", snapshot_id="snap-1", run_id="run-1", evidence_source="identifier_associations"
    )
    assert len(afce) == 1 and len(links) == 1
    assert afce[0]["transaction_ids_json"] != links[0]["transaction_ids_json"]


def test_case_runs_feedback_audit_and_rollback(repo: LineageRepository) -> None:
    repo.create_snapshot("ds-1", "snap-2", "2026-01-21T23:59:59Z", "USD")
    repo.create_run("run-2", "ds-1", "snap-2", "USD", "completed", "2026-01-22T00:00:00Z")

    repo.create_case(
        case_id="case-1",
        dataset_id="ds-1",
        status="open",
        ring_ids=["ring-1"],
        evidence_ids=["ev-1"],
        created_at="2026-01-15T00:00:00Z",
        run_id="run-1",
    )
    repo.attach_run_to_case(
        case_id="case-1", run_id="run-2", linked_at="2026-01-22T00:00:00Z", make_current=True
    )
    runs = repo.list_case_runs("case-1")
    assert [(r["run_id"], r["is_current"]) for r in runs] == [("run-1", 0), ("run-2", 1)]

    repo.record_feedback(
        feedback_id="fb-1",
        audit_event_id="aud-1",
        case_id="case-1",
        decision="approve",
        authenticated_reviewer_id="analyst-1",
        reviewed_at="2026-01-23T00:00:00Z",
    )
    audits = repo.list_audit_events("case-1")
    assert len(audits) == 1 and audits[0]["action"] == "feedback.approve"

    with pytest.raises(ValueError):
        repo.record_feedback(
            feedback_id="fb-2",
            audit_event_id="aud-2",
            case_id="case-1",
            decision="freeze",
            authenticated_reviewer_id="analyst-1",
            reviewed_at="2026-01-23T00:01:00Z",
        )

    # Foreign key failure rolls back cleanly
    with pytest.raises(NotFoundError):
        repo.record_feedback(
            feedback_id="fb-3",
            audit_event_id="aud-3",
            case_id="missing-case",
            decision="clear",
            authenticated_reviewer_id="analyst-1",
            reviewed_at="2026-01-23T00:02:00Z",
        )
