import json
from pathlib import Path

import pytest

from stratum_intelligence.spectra.features import FlowAmounts, compute_features
from stratum_intelligence.spectra.inputs import (
    AttributedTransfer,
    FlowHypothesis,
    ObservedTransfer,
    SpectraInputs,
    load_spectra_inputs,
)


def test_observed_and_attributed_totals_stay_separate_on_joined_fixture():
    fixture = Path(__file__).with_name("fixtures") / "spectra-inputs.json"
    inputs = load_spectra_inputs(**json.loads(fixture.read_bytes()))

    features = compute_features(inputs)

    assert features == compute_features(inputs)
    assert tuple(features) == ("A", "B")
    account = features["B"]
    assert (account.in_degree, account.out_degree, account.counterparty_count) == (1, 1, 2)
    assert account.observed_by_currency == {"INR": FlowAmounts(100, 90)}
    assert account.attributed_by_run == {
        "run-01": {"INR": FlowAmounts(75, 75)},
        "run-02": {"INR": FlowAmounts(60, 0)},
    }
    assert account.observed_by_currency["INR"].pass_through_ratio == 0.9
    assert account.observed_by_currency["INR"].retention_ratio == 0.1
    assert account.attributed_by_run["run-02"]["INR"].retention_ratio == 1


def _inputs(edges, *, include_attribution=False):
    transfers = tuple(
        ObservedTransfer(
            transaction_id=f"tx-{index}",
            dataset_id="synthetic-01",
            source_account_id=source,
            destination_account_id=destination,
            amount_minor=amount,
            currency=currency,
            timestamp="2026-01-01T10:00:00Z",
        )
        for index, (source, destination, amount, currency) in enumerate(edges, start=1)
    )
    hypotheses = ()
    if include_attribution:
        hypotheses = (
            FlowHypothesis(
                run_id="run-01",
                seed_transaction_ids=(),
                evidence_ids=(),
                budget_exhausted=False,
                allocations=tuple(
                    AttributedTransfer(f"al-{index}", transfer, transfer.amount_minor // 2)
                    for index, transfer in enumerate(transfers, start=1)
                ),
            ),
        )
    return SpectraInputs(
        ring_id="ring-01",
        snapshot_id="snap-01",
        graph_id="graph-01",
        as_of="2026-01-01T10:00:00Z",
        ring_account_ids=("B", "isolated"),
        candidate_score=0.7,
        observed_transfers=transfers,
        hypotheses=hypotheses,
    )


@pytest.mark.parametrize(
    ("edges", "degrees", "amounts", "attributed"),
    [
        (
            [("A", "B", 30, "INR"), ("C", "B", 20, "INR"), ("D", "B", 10, "INR")],
            (3, 0, 3),
            FlowAmounts(60, 0),
            FlowAmounts(30, 0),
        ),
        (
            [("B", "A", 30, "INR"), ("B", "C", 20, "INR"), ("B", "D", 10, "INR")],
            (0, 3, 3),
            FlowAmounts(0, 60),
            FlowAmounts(0, 30),
        ),
        (
            [("A", "B", 100, "INR"), ("B", "C", 80, "INR")],
            (1, 1, 2),
            FlowAmounts(100, 80),
            FlowAmounts(50, 40),
        ),
    ],
    ids=["fan-in", "fan-out", "chain"],
)
def test_simple_networks_have_hand_checked_features(edges, degrees, amounts, attributed):
    features = compute_features(_inputs(edges, include_attribution=True))

    account = features["B"]
    assert (account.in_degree, account.out_degree, account.counterparty_count) == degrees
    assert account.observed_by_currency == {"INR": amounts}
    assert account.attributed_by_run == {"run-01": {"INR": attributed}}

    isolated = features["isolated"]
    assert (isolated.in_degree, isolated.out_degree, isolated.counterparty_count) == (0, 0, 0)
    assert isolated.observed_by_currency == {}
    assert isolated.attributed_by_run == {"run-01": {}}


def test_repeat_counterparties_currency_and_self_transfers():
    inputs = _inputs(
        [
            ("A", "B", 10, "INR"),
            ("A", "B", 20, "INR"),
            ("B", "A", 40, "INR"),
            ("C", "B", 25, "USD"),
            ("B", "B", 5, "USD"),
            ("B", "D", 1, "EUR"),
        ],
        include_attribution=True,
    )
    account = compute_features(inputs)["B"]

    assert (account.in_degree, account.out_degree, account.counterparty_count) == (2, 2, 3)
    assert account.observed_by_currency == {
        "INR": FlowAmounts(30, 40),
        "USD": FlowAmounts(30, 5),
        "EUR": FlowAmounts(0, 1),
    }
    assert account.attributed_by_run == {
        "run-01": {"INR": FlowAmounts(15, 20), "USD": FlowAmounts(14, 2)}
    }
    inr = account.observed_by_currency["INR"]
    assert inr.net_retained_minor == -10
    assert inr.pass_through_ratio == pytest.approx(4 / 3)
    assert inr.retention_ratio == pytest.approx(-1 / 3)
    eur = account.observed_by_currency["EUR"]
    assert eur.pass_through_ratio is None
    assert eur.retention_ratio is None


def test_observed_coverage_with_no_afce_runs():
    inputs = _inputs([("A", "B", 30, "INR")])
    account = compute_features(inputs)["B"]

    assert account.observed_by_currency == {"INR": FlowAmounts(30, 0)}
    assert account.attributed_by_run == {}
