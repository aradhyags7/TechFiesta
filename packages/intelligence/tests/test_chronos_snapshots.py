import json
from copy import deepcopy
from datetime import date
from pathlib import Path

import pytest
from jsonschema import ValidationError

from stratum_intelligence.chronos.snapshots import daily_snapshot_records, prepare_snapshots


FIXTURE = Path(__file__).with_name("fixtures") / "spectra-aegis-inputs.json"


@pytest.fixture
def payload():
    return json.loads(FIXTURE.read_bytes())


def _ids(snapshot):
    return tuple(transfer.transaction_id for transfer in snapshot.observed_transfers)


def test_preserves_supplied_identity_and_observed_transactions(payload):
    original = deepcopy(payload)
    snapshot, = prepare_snapshots(payload["transactions"], [payload["snapshot"]])

    assert payload == original
    assert snapshot.snapshot_id == "snap-02"
    assert snapshot.graph_id == "graph-02"
    assert snapshot.as_of == "2026-01-01T10:06:00Z"
    assert snapshot.window_start == "2025-12-25T10:06:00Z"
    assert _ids(snapshot) == tuple(f"tx-{i:02d}" for i in range(1, 8))
    transfer = snapshot.observed_transfers[0]
    assert transfer.timestamp == "2026-01-01T10:00:00Z"
    assert (transfer.source_account_id, transfer.destination_account_id) == ("X", "B")
    assert (transfer.amount_minor, transfer.currency) == (100, "INR")
    assert transfer.dataset_id == "synthetic-02"


def test_daily_schedule_includes_empty_days_and_slices_rolling_windows(payload):
    day_1, day_2, day_3 = daily_snapshot_records(
        date(2026, 1, 1), date(2026, 1, 3), prefix="chronos-fixture"
    )
    transactions = payload["transactions"]
    snapshots = prepare_snapshots(
        iter(reversed(transactions)), [day_3, day_1, day_2], window_days=1
    )

    assert tuple(row.snapshot_id for row in snapshots) == tuple(
        f"chronos-fixture-snapshot-2026-01-0{day}" for day in (1, 2, 3)
    )
    assert snapshots[0].graph_id == "chronos-fixture-graph-2026-01-01"
    assert snapshots[0].as_of == "2026-01-01T00:00:00Z"
    assert _ids(snapshots[0]) == _ids(snapshots[2]) == ()
    assert _ids(snapshots[1]) == tuple(row["transaction_id"] for row in transactions)
    assert _ids(prepare_snapshots(transactions, [day_3])[0]) == _ids(snapshots[1])


def test_exact_boundaries_and_future_prefix_invariance(payload):
    snapshots = [payload["snapshot"] | {"as_of": "2026-01-01T10:00:00.123456789Z"}]
    example = payload["transactions"][0]
    by_time = (
        ("old", "2025-12-25T10:00:00.123456789Z"),
        ("first", "2025-12-25T10:00:00.123456790Z"),
        ("at-b", "2026-01-01T10:00:00.1234567890Z"),
        ("at-a", "2026-01-01T10:00:00.123456789Z"),
    )
    transactions = [
        example | {"transaction_id": tx_id, "timestamp": timestamp}
        for tx_id, timestamp in by_time
    ]
    expected = prepare_snapshots(transactions, snapshots)
    future = example | {
        "transaction_id": "future", "timestamp": "2026-01-01T10:00:00.123456790Z",
        "destination_account_id": "future-account",
    }
    assert _ids(expected[0]) == ("first", "at-a", "at-b")
    assert prepare_snapshots([future, *reversed(transactions)], snapshots) == expected


def test_validation_rejects_ambiguous_ids_and_mixed_datasets(payload):
    transactions = payload["transactions"]
    record = payload["snapshot"]
    with pytest.raises(ValueError, match="duplicate transaction ID"):
        prepare_snapshots([*transactions, transactions[0]], [record])
    with pytest.raises(ValueError, match="duplicate snapshot ID"):
        prepare_snapshots(transactions, [record, record])
    another_dataset = transactions[0] | {"dataset_id": "other", "transaction_id": "other"}
    with pytest.raises(ValueError, match="one dataset"):
        prepare_snapshots([*transactions, another_dataset], [record])


def test_validation_rejects_bad_timestamps_and_window_size(payload):
    record = payload["snapshot"]
    transactions = payload["transactions"]
    with pytest.raises(ValidationError, match="date-time"):
        prepare_snapshots(transactions, [record | {"as_of": "2026-02-30T00:00:00Z"}])
    with pytest.raises(ValidationError, match="date-time"):
        prepare_snapshots([transactions[0] | {"timestamp": "2026-02-30T00:00:00Z"}], [record])
    for window_days in (0, -1, 1.5, True):
        with pytest.raises(ValueError, match="positive integer"):
            prepare_snapshots(transactions, [record], window_days=window_days)
    with pytest.raises(ValueError, match="end date"):
        daily_snapshot_records(date(2026, 1, 2), date(2026, 1, 1), prefix="chronos-fixture")
