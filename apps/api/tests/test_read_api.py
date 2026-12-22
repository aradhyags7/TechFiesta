"""Integration tests for the v1 Read API backed by a real temporary SQLite DB."""

from __future__ import annotations

import pathlib

import pytest

from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories import LineageRepository
from stratum_api.database.repositories.read_queries import ReadQueryRepository
from stratum_api.routes.v1 import ReadAPIRouter


@pytest.fixture()
def api(tmp_path: pathlib.Path) -> ReadAPIRouter:
    conn = connect(tmp_path / "read_api.db")
    apply_migrations(conn)
    repo = LineageRepository(conn)
    repo.create_dataset("ds-1", "2026-01-01T00:00:00Z")
    repo.create_snapshot("ds-1", "snap-1", "2026-01-14T23:59:59Z", "USD")
    repo.create_run("run-1", "ds-1", "snap-1", "USD", "completed", "2026-01-15T00:00:00Z")

    for i in range(1, 4):
        repo.create_case(
            case_id=f"case-{i}",
            dataset_id="ds-1",
            status="open",
            ring_ids=["ring-1"],
            evidence_ids=["ev-1"],
            created_at=f"2026-01-1{i}T00:00:00Z",
            run_id="run-1",
        )

    repo.insert_risk_score(
        score_id="score-zero",
        dataset_id="ds-1",
        snapshot_id="snap-1",
        run_id="run-1",
        currency="USD",
        account_id="acct-zero",
        model_version="m1",
        score=0.0,
        as_of="2026-01-14T23:59:59Z",
    )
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
        explored=50,
        pruned=10,
        elapsed_ms=12,
    )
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
    return ReadAPIRouter(ReadQueryRepository(conn))


def test_cases_pagination_and_invalid_cursor(api: ReadAPIRouter) -> None:
    status, page1 = api.dispatch("GET", "/api/v1/cases", {"limit": "2", "dataset_id": "ds-1"})
    assert status == 200
    assert [c["case_id"] for c in page1["items"]] == ["case-3", "case-2"]
    assert page1["next_cursor"] is not None

    status, page2 = api.dispatch(
        "GET", "/api/v1/cases", {"limit": "2", "dataset_id": "ds-1", "cursor": page1["next_cursor"]}
    )
    assert status == 200
    assert [c["case_id"] for c in page2["items"]] == ["case-1"]
    assert page2["next_cursor"] is None

    status, err = api.dispatch("GET", "/api/v1/cases", {"cursor": "not-valid-base64!!!"})
    assert status == 400 and err["code"] == "invalid_cursor"


def test_get_case_and_missing(api: ReadAPIRouter) -> None:
    status, body = api.dispatch("GET", "/api/v1/cases/case-1")
    assert status == 200 and body["case_id"] == "case-1" and body["run_id"] == "run-1"
    status, _ = api.dispatch("GET", "/api/v1/cases/missing")
    assert status == 404


def test_risk_scores_distinguish_zero_from_missing(api: ReadAPIRouter) -> None:
    status, body = api.dispatch(
        "GET",
        "/api/v1/risk-scores",
        {"dataset_id": "ds-1", "account_ids": "acct-zero,acct-missing", "as_of": "2026-01-14T23:59:59Z"},
    )
    assert status == 200
    by_acc = {r["account_id"]: r for r in body["items"]}
    assert by_acc["acct-zero"]["score"] == 0.0 and by_acc["acct-zero"]["status"] == "present"
    assert by_acc["acct-missing"]["score"] is None and by_acc["acct-missing"]["status"] == "missing"


def test_afce_analysis_and_evidence(api: ReadAPIRouter) -> None:
    status, afce = api.dispatch("GET", "/api/v1/analysis/afce/run-1")
    assert status == 200
    assert afce["metrics"]["explored"] == 50
    assert afce["result"]["lineage_ring_ids"] == {"snap-1": "ring-1"}

    status, missing = api.dispatch("GET", "/api/v1/analysis/afce/run-missing")
    assert status == 404 and missing["code"] == "not_found"

    status, ev = api.dispatch("GET", "/api/v1/evidence", {"ids": "ev-1", "dataset_id": "ds-1"})
    assert status == 200
    assert len(ev["items"]) == 1 and ev["items"][0]["evidence_source"] == "afce_evidence"
