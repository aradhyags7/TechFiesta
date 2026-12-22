import json
from copy import deepcopy
from pathlib import Path

import pytest

from stratum_intelligence.aegis.exposure import compute_exposure
from stratum_intelligence.spectra.pipeline import run_spectra


FIXTURES = Path(__file__).with_name("fixtures")


@pytest.fixture
def handoff():
    return json.loads((FIXTURES / "spectra-aegis-inputs.json").read_bytes())


def test_exposure_uses_incoming_amounts_and_preserves_spectra_evidence(handoff):
    spectra = run_spectra(handoff)
    original = deepcopy(spectra)
    rows = compute_exposure(spectra)

    assert spectra == original
    assert [row.account_id for row in rows] == ["B", "L", "M"]
    for row in rows:
        assert (row.snapshot_id, row.ring_id, row.run_id) == ("snap-02", "ring-02", "run-03")
        assert row.evidence_ids == ("ev-03",)
        assert row.currency == "INR"
        assert not row.budget_exhausted
    collector, uncertain, merchant = rows
    assert collector.incoming_transaction_ids == ("tx-01", "tx-02")
    assert collector.allocation_ids == ("al-01", "al-02")
    assert (collector.exposure_minor, collector.observed_incoming_minor) == (150, 200)
    assert collector.exposure_ratio == 0.75
    assert (uncertain.exposure_minor, uncertain.observed_incoming_minor) == (5, 200)
    assert uncertain.exposure_ratio == 0.025
    assert merchant.incoming_transaction_ids == ("tx-03", "tx-04", "tx-05")
    assert merchant.allocation_ids == ()
    assert (merchant.exposure_minor, merchant.observed_incoming_minor) == (0, 225)
    assert merchant.exposure_ratio == 0


def test_competing_runs_keep_distinct_exposure_and_partial_status():
    payload = json.loads((FIXTURES / "spectra-inputs.json").read_bytes())
    rows = compute_exposure(run_spectra(payload))
    assert len(rows) == 4
    first_sender, first_recipient, second_sender, second_recipient = rows
    for sender in (first_sender, second_sender):
        assert sender.account_id == "A"
        assert sender.observed_incoming_minor == sender.exposure_minor == 0
        assert sender.exposure_ratio is None
    assert first_recipient.run_id == "run-01"
    assert first_recipient.exposure_ratio == 0.75
    assert not first_recipient.budget_exhausted
    assert second_recipient.run_id == "run-02"
    assert second_recipient.exposure_ratio == 0.6
    assert second_recipient.budget_exhausted
    assert first_recipient.allocation_ids == second_recipient.allocation_ids == ("al-01",)
    payload["requests"].reverse()
    payload["allocations"].reverse()
    assert compute_exposure(run_spectra(payload)) == rows


def test_split_transfers_and_currencies_are_counted_independently(handoff):
    handoff["transactions"][1]["currency"] = "USD"
    handoff["allocations"][1].update(currency="USD", amount_minor=100)
    handoff["results"][0]["allocation_ids"].append("split")
    handoff["allocations"].append(
        handoff["allocations"][0] | {"allocation_id": "split", "amount_minor": 5}
    )
    rows = compute_exposure(run_spectra(handoff))
    inr, usd = [row for row in rows if row.account_id == "B"]
    assert inr.currency == "INR"
    assert inr.incoming_transaction_ids == ("tx-01",)
    assert inr.allocation_ids == ("al-01", "split")
    assert inr.exposure_ratio == 0.8
    assert usd.currency == "USD"
    assert usd.exposure_ratio == 1


def test_missing_reconstruction_has_no_exposure_measurement(handoff):
    handoff.update(requests=[], results=[], allocations=[])
    assert compute_exposure(run_spectra(handoff)) == ()


def test_self_transfers_and_activity_outside_snapshot_do_not_change_exposure(handoff):
    expected = compute_exposure(run_spectra(handoff))
    transfer = handoff["transactions"][0]
    handoff["transactions"].append(
        transfer | {"transaction_id": "self", "source_account_id": "B"}
    )
    handoff["graph"]["transaction_ids"].append("self")
    handoff["allocations"].append(
        handoff["allocations"][0] | {"transaction_id": "self", "allocation_id": "self-al"}
    )
    handoff["results"][0]["allocation_ids"].append("self-al")
    handoff["transactions"].append(
        transfer | {"transaction_id": "later", "timestamp": "2026-01-02T10:00:00Z"}
    )
    assert compute_exposure(run_spectra(handoff)) == expected


def test_pipeline_rejects_allocations_above_transfer_capacity(handoff):
    handoff["results"][0]["allocation_ids"].append("extra")
    handoff["allocations"].append(
        handoff["allocations"][0] | {"allocation_id": "extra", "amount_minor": 26}
    )
    with pytest.raises(ValueError, match="exceed capacity"):
        compute_exposure(run_spectra(handoff))
