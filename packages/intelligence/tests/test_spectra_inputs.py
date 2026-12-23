import json
from copy import deepcopy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from stratum_intelligence.spectra.inputs import load_spectra_inputs


TESTS = Path(__file__).resolve().parent
SCHEMAS = TESTS.parents[2] / "contracts/schemas/v1"


@pytest.fixture
def payload():
    return json.loads((TESTS / "fixtures/spectra-inputs.json").read_bytes())


def test_fixture_matches_the_shared_contracts(payload):
    for field, schema_path in (
        ("candidate_ring", "ml/candidate-ring"),
        ("snapshot", "domain/snapshot"),
        ("graph", "domain/graph"),
        ("transactions", "domain/transaction"),
        ("requests", "engine/afce-request"),
        ("results", "engine/afce-result"),
        ("allocations", "engine/flow-allocation"),
    ):
        schema = json.loads((SCHEMAS / f"{schema_path}.schema.json").read_bytes())
        validator = Draft202012Validator(
            schema, format_checker=Draft202012Validator.FORMAT_CHECKER
        )
        value = payload[field]
        records = value if isinstance(value, list) else [value]
        for record in records:
            validator.validate(record)


def test_joins_by_full_reference_and_preserves_competing_runs(payload):
    original = deepcopy(payload)
    inputs = load_spectra_inputs(**payload)

    assert inputs == load_spectra_inputs(**payload)
    assert payload == original
    assert (inputs.ring_id, inputs.snapshot_id, inputs.graph_id) == (
        "ring-01", "snap-01", "graph-01"
    )
    assert inputs.ring_account_ids == ("A", "B")
    assert inputs.candidate_score == payload["candidate_ring"]["score"]
    first, second = inputs.observed_transfers
    assert (first.transaction_id, second.transaction_id) == ("tx-01", "tx-02")
    assert first.amount_minor == 100
    assert second.destination_account_id == "C"

    first_run, second_run = inputs.hypotheses
    assert first_run.run_id == "run-01"
    assert first_run.evidence_ids == ("ev-01",)
    assert first_run.seed_transaction_ids == ("tx-01",)
    assert not first_run.budget_exhausted
    assert [allocation.amount_minor for allocation in first_run.allocations] == [75, 75]
    assert first_run.allocations[0].transaction is first
    assert first_run.allocations[1].transaction is second
    assert second_run.run_id == "run-02"
    assert second_run.evidence_ids == ("ev-02",)
    assert second_run.budget_exhausted
    assert second_run.allocations[0].transaction is first
    assert second_run.allocations[0].amount_minor == 60


@pytest.mark.parametrize(
    ("field", "index", "key", "value", "error"),
    [
        ("candidate_ring", None, "snapshot_id", "other", "ring snapshot ID"),
        ("candidate_ring", None, "account_ids", ["X"], "account outside the graph"),
        ("snapshot", None, "graph_id", "other", "graph ID"),
        ("snapshot", None, "as_of", "2026-01-01T10:04:00Z", "after the selected snapshot"),
        ("requests", 0, "ring_id", "other", "another candidate ring"),
        ("requests", 0, "seed_transaction_ids", ["other"], "seed outside"),
        ("results", 1, "snapshot_id", "other", "another snapshot"),
        ("results", 1, "run_id", "other", "matching request and result"),
        ("results", 1, "allocation_ids", ["missing"], "missing allocation"),
        ("allocations", 2, "transaction_id", "other", "transaction outside the graph"),
        ("allocations", 2, "currency", "USD", "currency differs"),
        ("allocations", 1, "transaction_id", "tx-01", "exceed capacity"),
        ("transactions", 1, "transaction_id", "other", "missing graph transaction"),
        ("transactions", 1, "destination_account_id", "other", "account outside the graph"),
        ("transactions", 1, "dataset_id", "other", "one dataset"),
        ("transactions", 1, "timestamp", "2026-01-01T10:05:00.0000001Z", "after the graph cutoff"),
    ],
)
def test_rejects_invalid_links(payload, field, index, key, value, error):
    record = payload[field] if index is None else payload[field][index]
    record[key] = value
    with pytest.raises(ValueError, match=error):
        load_spectra_inputs(**payload)


def test_rejects_duplicate_allocation_keys(payload):
    payload["allocations"].append(payload["allocations"][0].copy())
    with pytest.raises(ValueError, match="duplicate flow allocation"):
        load_spectra_inputs(**payload)


def test_rejects_unreferenced_allocations(payload):
    payload["results"][0]["allocation_ids"] = []
    with pytest.raises(ValueError, match="unreferenced flow allocation"):
        load_spectra_inputs(**payload)


def test_accepts_a_snapshot_with_no_reconstruction_runs(payload):
    payload.update(requests=[], results=[], allocations=[])
    inputs = load_spectra_inputs(**payload)

    assert inputs.hypotheses == ()
    assert len(inputs.observed_transfers) == 2
