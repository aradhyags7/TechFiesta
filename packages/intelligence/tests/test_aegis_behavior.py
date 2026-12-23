import json
from copy import deepcopy
from pathlib import Path

import pytest

from stratum_intelligence.aegis.legitimate_behavior import compute_behavior
from stratum_intelligence.spectra.pipeline import run_spectra


FIXTURE = Path(__file__).with_name("fixtures") / "spectra-aegis-inputs.json"


@pytest.fixture
def payload():
    return json.loads(FIXTURE.read_bytes())


def _payment(payload, timestamp, source="D", destination="M", amount=100, currency="INR"):
    tx_id = f"extra-{len(payload['transactions'])}"
    transaction = payload["transactions"][0] | {
        "transaction_id": tx_id,
        "source_account_id": source,
        "destination_account_id": destination,
        "amount_minor": amount,
        "currency": currency,
        "timestamp": timestamp,
    }
    payload["transactions"].append(transaction)
    payload["graph"]["transaction_ids"].append(tx_id)
    return tx_id


def _merchant(payload, currency="INR"):
    return next(
        row for row in compute_behavior(run_spectra(payload))
        if row.participation.exposure.account_id == "M"
        and row.participation.exposure.currency == currency
    )


def test_short_snapshot_preserves_uncertainty_and_current_evidence(payload):
    merchant = _merchant(payload)
    assert merchant.history_start is None
    assert merchant.merchant_like_history is None
    assert merchant.returning_payer_share is None
    assert merchant.recurring_payments == ()
    assert merchant.current_receipt_ids == ("tx-03", "tx-04", "tx-05")
    assert merchant.current_payers == ("B", "D", "E")
    assert merchant.payers_outside_flow == ("D", "E")


def test_merchant_history_and_weekly_continuation_preserve_source_ids(payload):
    weekly = tuple(
        _payment(payload, f"2025-12-{day}T10:03:00Z") for day in (11, 18, 25)
    )
    _payment(payload, "2025-12-25T12:00:00Z", source="E")
    _payment(payload, "2025-12-26T12:00:00Z", source="X")
    spectra = run_spectra(payload)
    original = deepcopy(spectra)
    rows = compute_behavior(spectra)
    assert spectra == original
    merchant = rows[-1]
    assert merchant.history_start == "2025-12-11T10:03:00Z"
    assert merchant.historical_receipt_days == 4
    assert merchant.merchant_like_history is True
    assert merchant.historical_payers == ("D", "E", "X")
    assert merchant.returning_payer_share == pytest.approx(2 / 3)
    payment, = merchant.recurring_payments
    assert payment.historical_ids == weekly
    assert payment.continuation_ids == ("tx-04",)
    assert payment.amount_minor == 100
    payload["transactions"].reverse()
    assert compute_behavior(run_spectra(payload)) == rows


def test_monthly_outgoing_series_is_separate_from_receipts(payload):
    historical = tuple(
        _payment(payload, f"2025-{month}-01T08:00:00Z", source="M", destination="D")
        for month in ("10", "11", "12")
    )
    merchant = _merchant(payload)
    assert merchant.merchant_like_history is None
    payment, = merchant.recurring_payments
    assert payment.source_account_id == "M"
    assert payment.destination_account_id == "D"
    assert payment.historical_ids == historical
    assert payment.continuation_ids == ()


def test_irregular_receipts_do_not_establish_a_schedule(payload):
    for day in (1, 5, 21):
        _payment(payload, f"2025-12-{day:02}T09:00:00Z")
    merchant = _merchant(payload)
    assert merchant.recurring_payments == ()
    assert merchant.merchant_like_history is False


def test_current_payments_cannot_establish_their_own_history(payload):
    for day in (18, 25):
        _payment(payload, f"2025-12-{day}T10:03:00Z")
    _payment(payload, "2025-12-25T12:00:00Z")
    _payment(payload, "2025-12-11T10:03:00Z", currency="USD")
    _payment(payload, "2025-12-11T10:03:00Z", amount=99)
    _payment(payload, "2025-12-11T10:03:00Z", source="M", destination="M")
    assert _merchant(payload).recurring_payments == ()
    assert _merchant(payload, "USD").recurring_payments == ()


def test_review_boundary_uses_full_precision_and_excludes_future_rows(payload):
    prior = _payment(payload, "2026-01-01T09:59:59.9999999Z")
    boundary = _payment(payload, "2026-01-01T10:00:00Z")
    future = _payment(payload, "2026-01-01T10:06:00.0000001Z")
    payload["graph"]["transaction_ids"].remove(future)
    merchant = _merchant(payload)
    assert merchant.historical_receipt_ids == (prior,)
    assert merchant.current_receipt_ids == (boundary, "tx-03", "tx-04", "tx-05")


def test_runs_have_independent_windows_and_payer_context(payload):
    payload["requests"].append(payload["requests"][0] | {
        "run_id": "later", "seed_transaction_ids": ["tx-07"],
    })
    payload["results"].append(payload["results"][0] | {
        "run_id": "later", "allocation_ids": ["al-03"],
    })
    payload["allocations"].append(payload["allocations"][2] | {"run_id": "later"})
    extra = _payment(payload, "2026-01-01T10:05:30Z", source="X")
    merchants = {
        row.participation.exposure.run_id: row
        for row in compute_behavior(run_spectra(payload))
        if row.participation.exposure.account_id == "M"
    }
    assert merchants["later"].review_start == "2026-01-01T10:05:00Z"
    assert merchants["later"].historical_receipt_ids == ("tx-03", "tx-04", "tx-05")
    assert merchants["later"].current_receipt_ids == (extra,)
    assert merchants["later"].payers_outside_flow == ("X",)
    assert merchants["run-03"].payers_outside_flow == ("D", "E")
    assert merchants["run-03"].historical_receipt_ids == ()
