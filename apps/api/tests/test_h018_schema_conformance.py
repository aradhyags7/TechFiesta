"""Validate live ReadQueryRepository JSON outputs against H-018 Draft 2020-12 schemas."""

from __future__ import annotations

import json
import pathlib

import pytest

from stratum_api.database import apply_migrations, connect
from stratum_api.database.repositories import LineageRepository
from stratum_api.database.repositories.read_queries import ReadQueryRepository

_SCHEMAS = pathlib.Path(__file__).resolve().parents[3] / "contracts" / "schemas" / "v1"


def _validator(rel_path: str):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((_SCHEMAS / rel_path).read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


def test_read_queries_conform_to_h018_v1_schemas(tmp_path: pathlib.Path) -> None:
    v_ring = _validator("ml/candidate-ring.schema.json")
    v_rs = _validator("ml/risk-score-status.schema.json")
    v_ev = _validator("investigation/evidence.schema.json")
    v_link = _validator("intelligence/network-link.schema.json")
    v_op = _validator("intelligence/operation.schema.json")

    conn = connect(tmp_path / "h018.db")
    apply_migrations(conn)
    repo = LineageRepository(conn)
    repo.create_dataset("ds-1", "2026-01-01T00:00:00Z")
    repo.create_snapshot("ds-1", "snap-1", "2026-01-14T23:59:59Z", "USD")
    repo.create_run("run-1", "ds-1", "snap-1", "USD", "completed", "2026-01-15T00:00:00Z")
    repo.insert_risk_score(
        score_id="sc-1",
        dataset_id="ds-1",
        snapshot_id="snap-1",
        run_id="run-1",
        currency="USD",
        account_id="acct-1",
        model_version="m1",
        score=0.0,
        as_of="2026-01-14T23:59:59Z",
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
    with conn:
        conn.execute(
            "INSERT INTO candidate_rings (dataset_id, snapshot_id, run_id, currency, ring_id, account_ids_json, score) VALUES ('ds-1','snap-1','run-1','USD','ring-1','[\"acct-1\"]',0.8)"
        )
        conn.execute(
            "INSERT INTO network_links (link_id, dataset_id, snapshot_id, run_id, currency, source_ring_id, target_ring_id, kind, evidence_ids_json) VALUES ('lnk-1','ds-1','snap-1','run-1','USD','ring-1','ring-2','observed_transfer','[\"ev-1\"]')"
        )
        conn.execute(
            "INSERT INTO operations (dataset_id, snapshot_id, run_id, currency, operation_id, ring_ids_json, evidence_ids_json) VALUES ('ds-1','snap-1','run-1','USD','op-1','[\"ring-1\"]','[\"ev-1\"]')"
        )

    rq = ReadQueryRepository(conn)
    for ring in rq.list_rings(snapshot_id="snap-1", dataset_id="ds-1"):
        v_ring.validate(ring)
    for rs in rq.get_risk_scores(account_ids=["acct-1", "acct-missing"], as_of="2026-01-14T23:59:59Z", dataset_id="ds-1"):
        v_rs.validate(rs)
    for ev in rq.get_evidence_by_ids(evidence_ids=["ev-1"], dataset_id="ds-1"):
        v_ev.validate(ev)
    for lnk in rq.list_network_links(dataset_id="ds-1"):
        v_link.validate(lnk)
    for op in rq.list_operations(dataset_id="ds-1"):
        v_op.validate(op)
    conn.close()
