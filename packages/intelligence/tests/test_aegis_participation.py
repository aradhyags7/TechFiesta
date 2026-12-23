import json
from copy import deepcopy
from pathlib import Path

import pytest

from stratum_intelligence.aegis.participation import compute_participation
from stratum_intelligence.spectra.pipeline import run_spectra
from stratum_intelligence.spectra.temporal import HoldingLink


FIXTURES = Path(__file__).with_name("fixtures")


@pytest.fixture
def handoff():
    return json.loads((FIXTURES / "spectra-aegis-inputs.json").read_bytes())


def test_later_payments_alone_leave_forwarding_unknown(handoff):
    spectra = run_spectra(handoff)
    original = deepcopy(spectra)
    collector, low_exposure, merchant = compute_participation(spectra)

    assert original == spectra
    assert collector.exposure.account_id == "B"
    assert collector.subsequent_payment_ids == ("tx-03", "tx-06")
    assert collector.forwarded_minor is None
    assert collector.forwarding_ratio is None
    assert collector.rapid_forwarded_minor is None
    assert collector.repeated_counterparty_count == 0
    assert low_exposure.subsequent_payment_ids == ()
    assert merchant.exposure.exposure_minor == 0
    assert merchant.forwarding_ratio is None


def test_repeats_count_distinct_payments_in_either_direction(handoff):
    # X pays B twice. B later pays X once, without a positive allocation.
    handoff["transactions"][1]["source_account_id"] = "X"
    handoff["transactions"][2]["destination_account_id"] = "X"
    handoff["allocations"].append(
        handoff["allocations"][0] | {"allocation_id": "split", "amount_minor": 10}
    )
    handoff["results"][0]["allocation_ids"].append("split")

    row = compute_participation(run_spectra(handoff))[0]
    assert row.repeated_counterparty_count == 1
    assert row.repeated_attributed_counterparty_count == 1
    payer = next(item for item in row.interactions if item.counterparty_id == "X")
    assert payer.transaction_ids == ("tx-01", "tx-02", "tx-03")
    assert payer.attributed_transaction_ids == ("tx-01", "tx-02")

    handoff["allocations"][1]["amount_minor"] = 0
    row = compute_participation(run_spectra(handoff))[0]
    assert row.repeated_counterparty_count == 1
    assert row.repeated_attributed_counterparty_count == 0


def test_only_strictly_later_outflows_in_the_same_currency_count(handoff):
    handoff["transactions"][2]["timestamp"] = handoff["transactions"][0]["timestamp"]
    handoff["transactions"][5]["currency"] = "USD"
    handoff["allocations"][2]["currency"] = "USD"
    rows = compute_participation(run_spectra(handoff))
    inr, usd = [row for row in rows if row.exposure.account_id == "B"]
    assert inr.exposure.currency == "INR"
    assert usd.exposure.currency == "USD"
    assert inr.subsequent_payment_ids == usd.subsequent_payment_ids == ()
    assert usd.forwarding_ratio is None


def test_forwarding_links_follow_their_run_and_keep_partial_results_separate():
    payload = json.loads((FIXTURES / "spectra-inputs.json").read_bytes())
    link = HoldingLink("run-01", "al-01", "al-02", 60)
    spectra = run_spectra(payload, holding_links=iter([link]))
    first, second = [
        row for row in compute_participation(spectra) if row.exposure.account_id == "B"
    ]
    assert first.exposure.run_id == "run-01"
    assert first.forwarding_links == (link,)
    assert first.forwarded_minor == first.rapid_forwarded_minor == 60
    assert first.forwarding_ratio == 0.8
    assert second.exposure.run_id == "run-02"
    assert second.exposure.budget_exhausted
    assert second.subsequent_payment_ids == ("tx-02",)
    assert second.forwarding_links == ()
    assert second.forwarded_minor is None


def test_partial_matches_use_individual_holding_times(handoff):
    # The first link takes just over five minutes, the second four minutes.
    handoff["transactions"][5]["timestamp"] = "2026-01-01T10:05:00.0000001Z"
    links = [
        HoldingLink("run-03", "al-01", "al-03", 2),
        HoldingLink("run-03", "al-02", "al-03", 3),
    ]
    row = compute_participation(run_spectra(handoff, holding_links=links))[0]
    assert row.forwarded_minor == 5
    assert row.rapid_forwarded_minor == 3
    assert row.forwarding_ratio == pytest.approx(5 / 150)
    reversed_run = run_spectra(handoff, holding_links=reversed(links))
    assert compute_participation(reversed_run)[0] == row

    row = compute_participation(run_spectra(handoff, holding_links=links[:1]))[0]
    assert row.forwarded_minor == 2
    assert row.rapid_forwarded_minor == 0


def test_future_and_self_transfers_do_not_create_repeats(handoff):
    expected = compute_participation(run_spectra(handoff))
    first = handoff["transactions"][0]
    handoff["transactions"].append(first | {"transaction_id": "self", "source_account_id": "B"})
    handoff["graph"]["transaction_ids"].append("self")
    handoff["transactions"].append(
        first | {"transaction_id": "future", "timestamp": "2026-01-01T10:07:00Z"}
    )
    assert compute_participation(run_spectra(handoff)) == expected


def test_rejects_double_counted_outgoing_capacity(handoff):
    links = [
        HoldingLink("run-03", "al-01", "al-03", 3),
        HoldingLink("run-03", "al-02", "al-03", 3),
    ]
    with pytest.raises(ValueError, match="exceed an allocation"):
        compute_participation(run_spectra(handoff, holding_links=links))


def test_no_reconstruction_yields_no_participation_rows(handoff):
    handoff.update(requests=[], results=[], allocations=[])
    assert compute_participation(run_spectra(handoff)) == ()
