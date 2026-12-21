from copy import deepcopy

import pytest
from jsonschema import ValidationError

from stratum_intelligence.nexus.network_links import build_observed_links


GRAPH_CUTOFF = "2026-01-01T10:00:30.0000001Z"
SNAPSHOT_CUTOFF = "2026-01-01T10:01:00Z"


def _ring(ring_id, *members):
    return {
        "schema_version": "1.0.0", "ring_id": ring_id, "snapshot_id": "snap-1",
        "account_ids": list(members), "score": 0.7,
    }


def _transaction(tx_id, source, target, amount, timestamp, currency="INR"):
    return {
        "schema_version": "1.0.0", "transaction_id": tx_id, "dataset_id": "synthetic-nexus",
        "source_account_id": source, "destination_account_id": target, "amount_minor": amount,
        "currency": currency, "timestamp": f"2026-01-01T{timestamp}Z",
    }


@pytest.fixture
def payload():
    transfers = [
        _transaction("tx-b", "B", "D", 100, "10:00:10"),
        _transaction("tx-a", "A", "C", 30, "10:00:10"),
        _transaction("tx-foreign", "A", "C", 70, "10:00:30.0000001", "USD"),
        _transaction("tx-return", "C", "A", 15, "10:00:15"),
        _transaction("tx-internal", "A", "B", 12, "10:00:01"),
        _transaction("tx-external", "A", "X", 80, "10:00:05"),
        _transaction("tx-self", "A", "A", 10, "10:00:20"),
    ]
    return {
        "snapshot": {
            "schema_version": "1.0.0", "snapshot_id": "snap-1", "graph_id": "graph-1",
            "as_of": SNAPSHOT_CUTOFF,
        },
        "graph": {
            "schema_version": "1.0.0", "graph_id": "graph-1", "account_ids": list("ABCDEX"),
            "transaction_ids": [row["transaction_id"] for row in transfers], "as_of": GRAPH_CUTOFF,
        },
        "candidate_rings": [_ring("left", "A", "B"), _ring("right", "C", "D"), _ring("isolated", "E")],
        "transactions": transfers,
    }


def test_links_preserve_direction_transaction_provenance_and_currency(payload):
    original = deepcopy(payload)
    result = build_observed_links(**payload)
    assert payload == original
    assert (result.snapshot_id, result.graph_id) == ("snap-1", "graph-1")
    assert (result.as_of, result.graph_as_of) == (SNAPSHOT_CUTOFF, GRAPH_CUTOFF)
    assert [ring.ring_id for ring in result.rings] == ["isolated", "left", "right"]
    assert result.rings[1].candidate_score == 0.7
    assert result.ambiguous_transfers == ()

    outward, backward = result.links
    assert (outward.kind, outward.source_ring_id, outward.target_ring_id) == (
        "observed_transfer", "left", "right",
    )
    assert outward.transaction_ids == ("tx-a", "tx-b", "tx-foreign")
    assert outward.value_by_currency_minor == {"INR": 130, "USD": 70}
    assert outward.transfers[-1].timestamp == GRAPH_CUTOFF
    assert outward.transfers[-1].dataset_id == "synthetic-nexus"
    assert (backward.source_ring_id, backward.target_ring_id) == ("right", "left")
    assert backward.transaction_ids == ("tx-return",)
    assert backward.value_by_currency_minor == {"INR": 15}


def test_overlapping_memberships_keep_each_ambiguous_transfer_once(payload):
    payload["candidate_rings"].append(_ring("overlap", "A", "D"))
    result = build_observed_links(**payload)
    assert result.links == ()
    ambiguous = {row.transfer.transaction_id: row for row in result.ambiguous_transfers}
    assert len(result.ambiguous_transfers) == len(ambiguous) == 5
    assert ambiguous["tx-a"].source_ring_ids == ("left", "overlap")
    assert ambiguous["tx-a"].target_ring_ids == ("right",)
    assert ambiguous["tx-b"].source_ring_ids == ("left",)
    assert ambiguous["tx-b"].target_ring_ids == ("overlap", "right")
    assert ambiguous["tx-internal"].target_ring_ids == ("left",)
    assert "tx-self" not in ambiguous

    payload["candidate_rings"][-1]["account_ids"].remove("D")
    result = build_observed_links(**payload)
    link, = result.links
    assert link.transaction_ids == ("tx-b",)
    assert len(result.ambiguous_transfers) == 4


def test_input_order_and_future_ledger_rows_leave_selected_links_unchanged(payload):
    original = build_observed_links(**payload)
    for key in ("candidate_rings", "transactions"):
        payload[key].reverse()
    payload["graph"]["transaction_ids"].reverse()
    for ring in payload["candidate_rings"]:
        ring["account_ids"].reverse()
    payload["transactions"].append(
        _transaction("next", "D", "B", 99, "10:00:30.0000002"),
    )
    assert build_observed_links(**payload) == original
    payload["graph"]["transaction_ids"].append("next")
    with pytest.raises(ValueError, match="after the graph cutoff"):
        build_observed_links(**payload)


@pytest.mark.parametrize("field,message", [
    ("graph_id", "graph ID does not match"),
    ("graph_cutoff", "graph cutoff is after"),
    ("ring_snapshot", "belongs to another snapshot"),
    ("ring_account", "account outside the graph"),
    ("ring_duplicate", "duplicate Nexus candidate ring"),
    ("missing_transfer", "missing graph transaction"),
    ("mixed_dataset", "one dataset"),
])
def test_rejects_unresolved_or_incompatible_records(payload, field, message):
    if field == "graph_id":
        payload["snapshot"]["graph_id"] = "other"
    elif field == "graph_cutoff":
        payload["graph"]["as_of"] = "2026-01-01T10:01:00.0000001Z"
    elif field == "ring_snapshot":
        payload["candidate_rings"][0]["snapshot_id"] = "other"
    elif field == "ring_account":
        payload["candidate_rings"][0]["account_ids"].append("Y")
    elif field == "ring_duplicate":
        payload["candidate_rings"].append(payload["candidate_rings"][0])
    elif field == "missing_transfer":
        payload["transactions"].pop()
    else:
        payload["transactions"][0]["dataset_id"] = "different"
    with pytest.raises(ValueError, match=message):
        build_observed_links(**payload)


def test_rejects_unshared_input_fields_and_duplicate_transaction_ids(payload):
    payload["transactions"][0]["inferred"] = True
    with pytest.raises(ValidationError, match="Additional properties"):
        build_observed_links(**payload)
    del payload["transactions"][0]["inferred"]
    payload["transactions"].append(payload["transactions"][0])
    with pytest.raises(ValueError, match="duplicate transaction ID"):
        build_observed_links(**payload)


def test_snapshot_without_a_cross_ring_transfer_has_no_links(payload):
    payload["graph"]["transaction_ids"] = ["tx-internal", "tx-self", "tx-external"]
    result = build_observed_links(**payload)
    assert result.links == result.ambiguous_transfers == ()
    assert len(result.rings) == 3
