import json
from copy import deepcopy
from pathlib import Path

import pytest

from stratum_intelligence.genome.behavior import CounterpartyBehavior, compute_behavioral_descriptors
from stratum_intelligence.spectra.pipeline import run_spectra
from stratum_intelligence.spectra.temporal import HoldingLink


FIXTURES = Path(__file__).with_name("fixtures")


def _payload(name="spectra-inputs.json"):
    return json.loads((FIXTURES / name).read_bytes())


def _votes(role_mix):
    return {row.role: row.account_count for row in role_mix if row.account_count}


def _proportions(role_mix):
    return {row.role: row.proportion for row in role_mix}


def test_observed_counterparties_and_role_mix_preserve_snapshot_evidence():
    payload = _payload("spectra-aegis-inputs.json")
    original = deepcopy(payload)
    spectra = run_spectra(payload)
    result = compute_behavioral_descriptors(spectra)

    assert result.spectra is spectra
    assert payload == original
    assert result.observed == (CounterpartyBehavior("INR", 7, 7, 0, 0, 0, 4),)
    assert _votes(result.role_mix) == {"collector": 1, "bystander": 1, "unknown": 1}
    assert len(result.role_mix) == 8
    assert _proportions(result.role_mix)["pass_through"] == 0
    assert _proportions(result.role_mix)["unknown"] == pytest.approx(1 / 3)
    run, = result.runs
    assert run.hypothesis.evidence_ids == ("ev-03",)
    assert run.counterparties == (CounterpartyBehavior("INR", 3, 3, 0, 0, 0, 2),)
    local, = run.role_mix
    assert (local.currency, local.evidence_account_count) == ("INR", 3)
    assert _votes(local.roles) == _votes(result.role_mix)


def _append_payment(payload, tx_id, source, target, currency, *, include_in_graph=True):
    payload["transactions"].append(payload["transactions"][0] | {
        "transaction_id": tx_id, "source_account_id": source, "destination_account_id": target,
        "currency": currency,
    })
    if include_in_graph:
        payload["graph"]["transaction_ids"].append(tx_id)


def _append_allocation(payload, alloc_id, tx_id, amount, currency="INR"):
    payload["allocations"].append(payload["allocations"][-1] | {
        "allocation_id": alloc_id, "transaction_id": tx_id, "amount_minor": amount,
        "currency": currency,
    })
    payload["results"][1]["allocation_ids"].append(alloc_id)


def test_reciprocal_and_repeat_pairs_use_distinct_payments_per_currency_and_run():
    payload = _payload()
    _append_payment(payload, "return", "B", "A", "INR")
    _append_payment(payload, "usd", "A", "B", "USD")
    _append_payment(payload, "self", "A", "A", "INR")
    payload["graph"]["account_ids"].append("D")
    _append_payment(payload, "outside", "C", "D", "INR")
    _append_allocation(payload, "reverse", "return", 20)
    _append_allocation(payload, "split", "tx-01", 20)
    _append_allocation(payload, "zero-usd", "usd", 0, "USD")

    result = compute_behavioral_descriptors(run_spectra(payload))
    inr, usd = result.observed
    assert inr == CounterpartyBehavior("INR", 3, 2, 1, 2, 1, 1)
    assert inr.repeated_pair_share == inr.reciprocal_pair_share == 0.5
    assert inr.repeated_transaction_share == pytest.approx(2 / 3)
    assert usd == CounterpartyBehavior("USD", 1, 1, 0, 0, 0, 0)
    complete, partial = result.runs
    assert complete.counterparties == (inr,)
    assert partial.hypothesis.budget_exhausted
    assert partial.counterparties == (CounterpartyBehavior("INR", 1, 1, 0, 0, 0, 0),)
    assert [row.currency for row in complete.role_mix] == ["INR", "USD"]


def test_repeat_payments_in_one_direction_are_not_reciprocal_and_future_rows_are_ignored():
    payload = _payload()
    _append_payment(payload, "repeat", "A", "B", "INR")
    _append_payment(payload, "future", "B", "A", "INR", include_in_graph=False)
    payload["transactions"][-1]["timestamp"] = "2026-01-02T10:00:00Z"

    result = compute_behavioral_descriptors(run_spectra(payload))
    assert result.observed == (CounterpartyBehavior("INR", 3, 2, 1, 2, 0, 1),)
    assert result.runs[0].counterparties[0].repeated_pair_count == 0


def test_roles_use_all_members_and_distinguish_partial_run_and_missing_member_evidence():
    payload = _payload()
    payload["candidate_ring"]["account_ids"].append("isolated")
    payload["graph"]["account_ids"].append("isolated")
    spectra = run_spectra(payload, holding_links=[HoldingLink("run-01", "al-01", "al-02", 75)])
    result = compute_behavioral_descriptors(spectra)

    assert _votes(result.role_mix) == {"unknown": 3}
    complete, partial = result.runs
    active, = complete.role_mix
    assert active.evidence_account_count == 2
    assert _votes(active.roles) == {"pass_through": 1, "unknown": 2}
    assert _proportions(active.roles)["pass_through"] == pytest.approx(1 / 3)
    assert _proportions(active.roles)["unknown"] == pytest.approx(2 / 3)
    incomplete, = partial.role_mix
    assert incomplete.evidence_account_count == 2
    assert _votes(incomplete.roles) == {"unknown": 3}
    assert partial.hypothesis.budget_exhausted is True


def test_currency_scoped_role_mix_keeps_a_known_role_when_other_currency_is_unknown():
    payload = _payload("spectra-aegis-inputs.json")
    _append_payment(payload, "usd", "X", "B", "USD")
    result = compute_behavioral_descriptors(run_spectra(payload))

    assert _votes(result.role_mix) == {"bystander": 1, "unknown": 2}
    inr, usd = result.runs[0].role_mix
    assert inr.currency == "INR"
    assert _votes(inr.roles) == {"collector": 1, "bystander": 1, "unknown": 1}
    assert usd.currency == "USD"
    assert usd.evidence_account_count == 1
    assert _votes(usd.roles) == {"unknown": 3}


def test_empty_rings_and_missing_reconstructions_preserve_missingness():
    payload = _payload()
    payload.update(requests=[], results=[], allocations=[])
    result = compute_behavioral_descriptors(run_spectra(payload))
    assert result.observed[0].transaction_count == 2
    assert _votes(result.role_mix) == {"unknown": 2}
    assert result.runs == ()

    payload["candidate_ring"]["account_ids"] = []
    empty = compute_behavioral_descriptors(run_spectra(payload))
    assert empty.observed == empty.runs == ()
    assert len(empty.role_mix) == 8
    assert all(row.account_count == 0 and row.proportion is None for row in empty.role_mix)


def test_values_do_not_depend_on_account_labels_or_input_order():
    payload = _payload("spectra-aegis-inputs.json")
    expected = compute_behavioral_descriptors(run_spectra(payload))
    names = {account: f"new-{i}" for i, account in enumerate(reversed(payload["graph"]["account_ids"]))}
    for field in ("graph", "candidate_ring"):
        payload[field]["account_ids"] = [
            names[account] for account in reversed(payload[field]["account_ids"])
        ]
    for transfer in payload["transactions"]:
        for field in ("source_account_id", "destination_account_id"):
            transfer[field] = names[transfer[field]]
    for field in ("transactions", "requests", "results", "allocations"):
        payload[field].reverse()
    actual = compute_behavioral_descriptors(run_spectra(payload))
    assert actual.observed == expected.observed
    assert actual.role_mix == expected.role_mix
    assert [(run.counterparties, run.role_mix) for run in actual.runs] == [
        (run.counterparties, run.role_mix) for run in expected.runs
    ]
