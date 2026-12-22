import json
from copy import deepcopy
from pathlib import Path

import pytest

from stratum_intelligence.genome.financial import compute_financial_descriptors
from stratum_intelligence.spectra.features import FlowAmounts
from stratum_intelligence.spectra.pipeline import run_spectra


FIXTURES = Path(__file__).with_name("fixtures")


def _payload(name="spectra-inputs.json"):
    return json.loads((FIXTURES / name).read_bytes())


def _financial(payload):
    return compute_financial_descriptors(run_spectra(payload).inputs)


def test_internal_payments_count_once_and_leave_boundary_retention_unchanged():
    payload = _payload("spectra-aegis-inputs.json")
    original = deepcopy(payload)
    result = _financial(payload)
    observed, = result.observed
    run, = result.runs
    attributed, = run.by_currency

    assert payload == original
    assert result.inputs.snapshot_id == "snap-02"
    assert observed.boundary == FlowAmounts(incoming_minor=575, outgoing_minor=0)
    assert observed.boundary.net_retained_minor == 575
    assert observed.boundary.retention_ratio == 1
    assert observed.internal_minor == 50
    assert observed.gross_transfer_minor == 625
    assert observed.incoming.total_minor == 625
    assert observed.incoming.largest_account_share == pytest.approx(225 / 625)
    assert observed.incoming.herfindahl_index == pytest.approx((200**2 + 225**2 + 200**2) / 625**2)
    assert observed.outgoing.total_minor == 50
    assert observed.outgoing.herfindahl_index == 1
    assert attributed.boundary == FlowAmounts(incoming_minor=150, outgoing_minor=0)
    assert attributed.internal_minor == 5
    assert attributed.gross_transfer_minor == 155
    assert attributed.incoming.largest_account_share == pytest.approx(150 / 155)
    assert run.hypothesis.evidence_ids == ("ev-03",)


def test_each_hypothesis_preserves_its_own_value_even_for_overlapping_allocations():
    observed_and_runs = _financial(_payload())
    observed, = observed_and_runs.observed
    complete, partial = observed_and_runs.runs
    assert observed.boundary == FlowAmounts(0, 90)
    assert observed.internal_minor == 100
    assert observed.gross_transfer_minor == 190
    assert observed.boundary.retention_ratio is None
    assert [run.hypothesis.run_id for run in (complete, partial)] == ["run-01", "run-02"]
    assert not complete.hypothesis.budget_exhausted
    assert partial.hypothesis.budget_exhausted
    assert [run.by_currency[0].gross_transfer_minor for run in (complete, partial)] == [150, 60]
    assert partial.by_currency[0].boundary == FlowAmounts(0, 0)
    assert partial.by_currency[0].boundary_balance_ratio is None
    assert [
        (allocation.allocation_id, allocation.transaction.transaction_id)
        for allocation in partial.hypothesis.allocations
    ] == [("al-01", "tx-01")]


def test_retention_is_signed_and_boundary_balance_has_an_independent_denominator():
    payload = _payload()
    payload["candidate_ring"]["account_ids"] = ["B"]
    payload["transactions"][1]["amount_minor"] = 150
    result = _financial(payload)
    observed, = result.observed
    complete, partial = result.runs
    balanced, = complete.by_currency
    assert observed.boundary == FlowAmounts(100, 150)
    assert observed.boundary.net_retained_minor == -50
    assert observed.boundary.retention_ratio == -0.5
    assert observed.boundary_balance_ratio == pytest.approx(2 / 3)
    assert observed.boundary.pass_through_ratio == 1.5
    assert balanced.boundary == FlowAmounts(75, 75)
    assert balanced.boundary_balance_ratio == 1
    assert partial.by_currency[0].boundary_balance_ratio == 0


def test_observed_and_attributed_currency_buckets_distinguish_absence_from_explicit_zero():
    payload = _payload()
    payload["transactions"][1]["currency"] = "USD"
    payload["allocations"][1]["currency"] = "USD"
    baseline = _financial(payload)
    partial = baseline.runs[-1]
    assert [row.currency for row in baseline.observed] == ["INR", "USD"]
    assert [row.currency for row in baseline.runs[0].by_currency] == ["INR", "USD"]
    assert [row.currency for row in partial.by_currency] == ["INR"]

    payload["allocations"].append(payload["allocations"][1] | {"run_id": "run-02", "amount_minor": 0})
    payload["results"][0]["allocation_ids"].append("al-02")
    inr, usd = _financial(payload).runs[-1].by_currency
    assert inr == partial.by_currency[0]
    assert usd.currency == "USD"
    assert usd.gross_transfer_minor == 0
    assert usd.outgoing.herfindahl_index is None
    assert usd.incoming.largest_account_share is None
    assert usd.boundary_balance_ratio is None


def test_split_allocations_aggregate_before_computing_concentration():
    payload = _payload("spectra-aegis-inputs.json")
    baseline = _financial(payload)
    original = payload["allocations"][0]
    payload["allocations"].append(original | {"allocation_id": "al-split", "amount_minor": 40})
    original["amount_minor"] = 35
    payload["results"][0]["allocation_ids"].append("al-split")
    split = _financial(payload)
    assert split.observed == baseline.observed
    assert split.runs[0].by_currency == baseline.runs[0].by_currency
    assert any(row.allocation_id == "al-split" for row in split.runs[0].hypothesis.allocations)


def test_self_transfers_external_only_and_future_activity_leave_descriptors_unchanged():
    payload = _payload()
    baseline = _financial(payload)
    example = payload["transactions"][0]
    payload["graph"]["account_ids"].append("D")
    payload["transactions"].append(example | {"transaction_id": "future", "timestamp": "2026-01-02T10:00:00Z"})
    for source, target in [("A", "A"), ("C", "D")]:
        tx_id = f"{source}-{target}"
        payload["transactions"].append(example | {
            "transaction_id": tx_id, "source_account_id": source, "destination_account_id": target,
        })
        payload["graph"]["transaction_ids"].append(tx_id)
        payload["allocations"].append(payload["allocations"][-1] | {
            "transaction_id": tx_id, "allocation_id": tx_id,
        })
        payload["results"][1]["allocation_ids"].append(tx_id)
    updated = _financial(payload)
    assert updated.observed == baseline.observed
    assert [row.by_currency for row in updated.runs] == [row.by_currency for row in baseline.runs]


def test_reordered_and_relabeled_transfers_preserve_financial_values():
    payload = _payload("spectra-aegis-inputs.json")
    baseline = _financial(payload)
    names = {account: f"renamed-{i}" for i, account in enumerate(reversed(payload["graph"]["account_ids"]))}
    for key in ("graph", "candidate_ring"):
        payload[key]["account_ids"] = [names[account] for account in reversed(payload[key]["account_ids"])]
    for transfer in payload["transactions"]:
        for key in ("source_account_id", "destination_account_id"):
            transfer[key] = names[transfer[key]]
    for key in ("transactions", "allocations", "requests", "results"):
        payload[key].reverse()
    updated = _financial(payload)
    assert updated.observed == baseline.observed
    assert [row.by_currency for row in updated.runs] == [row.by_currency for row in baseline.runs]


def test_large_totals_remain_exact_in_minor_units_and_no_runs_remain_empty():
    payload = _payload()
    maximum = 9007199254740991
    payload["candidate_ring"]["account_ids"] = ["B"]
    payload.update(allocations=[], requests=[], results=[])
    tx, _ = payload["transactions"]
    tx["amount_minor"] = maximum
    payload["transactions"].append(tx | {"transaction_id": "second-inflow", "amount_minor": maximum - 1})
    payload["graph"]["transaction_ids"].append("second-inflow")
    result = _financial(payload)
    row, = result.observed
    assert result.runs == ()
    assert isinstance(row.incoming.total_minor, int)
    assert row.boundary.incoming_minor == 2 * maximum - 1
    assert row.gross_transfer_minor == 2 * maximum - 1 + 90
    assert row.incoming.largest_account_share == row.incoming.herfindahl_index == 1
