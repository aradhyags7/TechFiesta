import json
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from stratum_intelligence.aegis.assessment import assess_accounts
from stratum_intelligence.spectra.pipeline import run_spectra
from stratum_intelligence.spectra.temporal import HoldingLink


FIXTURES = Path(__file__).with_name("fixtures")


@pytest.fixture
def handoff():
    return json.loads((FIXTURES / "spectra-aegis-inputs.json").read_bytes())


def _add_receipt(payload, source, destination, timestamp, amount, currency="INR"):
    tx_id = f"extra-{len(payload['transactions'])}"
    payload["transactions"].append(payload["transactions"][0] | {
        "transaction_id": tx_id,
        "source_account_id": source,
        "destination_account_id": destination,
        "timestamp": timestamp,
        "amount_minor": amount,
        "currency": currency,
    })
    payload["graph"]["transaction_ids"].append(tx_id)
    return tx_id


def _attribute(payload, tx_id, amount):
    allocation_id = f"al-{tx_id}"
    payload["allocations"].append(payload["allocations"][0] | {
        "allocation_id": allocation_id, "transaction_id": tx_id, "amount_minor": amount,
    })
    payload["results"][0]["allocation_ids"].append(allocation_id)


def test_sparse_history_and_role_or_exposure_alone_are_inconclusive(handoff):
    spectra = run_spectra(handoff)
    original = deepcopy(spectra)
    rows = assess_accounts(spectra)
    assert spectra == original
    collector, low, merchant = rows
    assert collector.role_evidence.role == "collector"
    assert collector.exposure.exposure_ratio == 0.75
    assert collector.behavior.participation.subsequent_payment_ids == ("tx-03", "tx-06")
    assert any("Forwarding is unknown" in note for note in collector.uncertainties)
    assert low.exposure.exposure_ratio == 0.025
    assert merchant.role_evidence.role == "bystander"
    assert all(row.outlook == "uncertain" and row.review_required for row in rows)
    assert all(row.reasons and row.uncertainties for row in rows)
    with pytest.raises(FrozenInstanceError):
        merchant.review_required = False
    with pytest.raises((ValueError, TypeError)):
        replace(collector, review_required=False)


@pytest.mark.parametrize("amount,outlook", [(15, "possible_bystander"), (16, "uncertain")])
def test_low_exposure_boundary_keeps_financial_evidence(handoff, amount, outlook):
    for day, source in enumerate(("D", "E", "X"), 1):
        _add_receipt(handoff, source, "M", f"2025-12-0{day}T12:00:00Z", 25)
    _attribute(handoff, "tx-03", amount)
    row = assess_accounts(run_spectra(handoff))[-1]
    assert row.outlook == outlook
    assert row.review_required is True
    assert row.behavior.merchant_like_history is True
    assert row.behavior.payers_outside_flow == ("D", "E")
    assert row.exposure.exposure_ratio == amount / 300
    assert row.exposure.allocation_ids == ("al-tx-03",)
    assert row.exposure.evidence_ids == ("ev-03",)
    assert "tx-03" in row.role_evidence.transaction_ids
    assert row.as_of == handoff["snapshot"]["as_of"]
    handoff["results"][0]["budget_exhausted"] = True
    assert assess_accounts(run_spectra(handoff))[-1].outlook == "uncertain"


def test_continuing_receipts_need_diverse_current_payers_and_no_later_outflow(handoff):
    for day in (11, 18, 25):
        _add_receipt(handoff, "D", "M", f"2025-12-{day}T10:03:00Z", 100)
    _attribute(handoff, "tx-03", 5)
    row = assess_accounts(run_spectra(handoff))[-1]
    assert row.behavior.merchant_like_history is False
    assert row.outlook == "possible_bystander"
    handoff["transactions"][4]["source_account_id"] = "D"
    assert assess_accounts(run_spectra(handoff))[-1].outlook == "uncertain"
    handoff["transactions"][4]["source_account_id"] = "E"
    _add_receipt(handoff, "M", "D", "2026-01-01T10:06:00Z", 5)
    assert assess_accounts(run_spectra(handoff))[-1].outlook == "uncertain"


def test_linked_forwarding_and_partial_alternative_stay_separate():
    payload = json.loads((FIXTURES / "spectra-inputs.json").read_bytes())
    link = HoldingLink("run-01", "al-01", "al-02", 75)
    spectra = run_spectra(payload, holding_links=(link,))
    sender, active, _, partial = assess_accounts(spectra)
    assert sender.exposure.exposure_ratio is None
    assert sender.outlook == "uncertain"
    assert spectra.proposals["B"].role == "unknown"
    assert active.role_evidence.role == "pass_through"
    assert active.behavior.participation.forwarding_links == (link,)
    assert active.outlook == "possible_participant"
    assert active.review_required is True
    assert any("roles differ" in note for note in active.uncertainties)
    assert partial.outlook == "uncertain"
    assert partial.behavior.participation.forwarding_links == ()
    assert [row.exposure.exposure_minor for row in (active, partial)] == [75, 60]
    assert [row.role_evidence.evidence_ids for row in (active, partial)] == [
        ("ev-01",), ("ev-02",)
    ]


@pytest.mark.parametrize("incoming,outlook", [(150, "possible_participant"), (151, "uncertain")])
def test_verified_forwarding_still_requires_high_exposure(incoming, outlook):
    payload = json.loads((FIXTURES / "spectra-inputs.json").read_bytes())
    payload["transactions"][0]["amount_minor"] = incoming
    link = HoldingLink("run-01", "al-01", "al-02", 75)
    row = assess_accounts(run_spectra(payload, holding_links=(link,)))[1]
    assert row.role_evidence.role == "pass_through"
    assert row.outlook == outlook


def test_repeated_attribution_and_conflicting_history_are_currency_specific(handoff):
    tx_id = _add_receipt(handoff, "X", "B", "2026-01-01T10:01:30Z", 10)
    _attribute(handoff, tx_id, 10)
    for day, source in enumerate(("X", "Y", "D"), 1):
        _add_receipt(handoff, source, "B", f"2025-12-0{day}T12:00:00Z", 1, "USD")
    inr, usd = assess_accounts(run_spectra(handoff))[:2]
    assert inr.outlook == "possible_participant"
    assert inr.role_evidence.currency == "INR"
    assert usd.role_evidence.currency == "USD"
    assert usd.outlook == "uncertain"
    for day, source in enumerate(("X", "Y", "D"), 1):
        _add_receipt(handoff, source, "B", f"2025-12-0{day}T12:00:00Z", 1)
    rows = assess_accounts(run_spectra(handoff))
    assert rows[0].outlook == "uncertain"
    assert any("overlap" in note for note in rows[0].uncertainties)
    handoff["transactions"].reverse()
    assert assess_accounts(run_spectra(handoff)) == rows


def test_no_reconstruction_produces_no_assessment(handoff):
    handoff.update(requests=[], results=[], allocations=[])
    assert assess_accounts(run_spectra(handoff)) == ()
