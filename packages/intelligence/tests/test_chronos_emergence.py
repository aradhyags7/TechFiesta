from dataclasses import replace
from datetime import date, timedelta

import pytest
from jsonschema import ValidationError

from stratum_intelligence.chronos.change_points import detect_change_points
from stratum_intelligence.chronos.emergence import estimate_emergence
from stratum_intelligence.chronos.evolution import compute_evolution
from stratum_intelligence.chronos.snapshots import daily_snapshot_records, prepare_snapshots


@pytest.fixture
def confirmed_change():
    first_day = date(2026, 1, 1)
    counts = [1, 1, 1, 1, 5, 5]
    records = daily_snapshot_records(
        first_day + timedelta(days=1), first_day + timedelta(days=len(counts)), prefix="onset"
    )
    transactions = [
        {
            "schema_version": "1.0.0",
            "transaction_id": f"tx-{day}-{index}",
            "dataset_id": "synthetic-onset",
            "source_account_id": "A",
            "destination_account_id": "B",
            "amount_minor": 1,
            "currency": "INR",
            "timestamp": f"{first_day + timedelta(days=day)}T12:00:00Z",
        }
        for day, count in enumerate(counts)
        for index in range(count)
    ]
    snapshots = prepare_snapshots(transactions, records, window_days=1)
    change, = detect_change_points(compute_evolution(snapshots))
    return change, {snapshot.snapshot_id: snapshot.as_of for snapshot in snapshots}


def test_delayed_baseline_evidence_and_recorded_detection_preserve_three_times(confirmed_change):
    change, available = confirmed_change
    earliest = change.evidence.baseline_snapshot_ids[0]
    available[earliest] = "2026-01-08T12:00:00Z"
    recorded_at = "2026-01-09T09:15:00Z"
    result = estimate_emergence("synthetic-ring", change, available_at=available, detected_at=recorded_at)

    assert result.estimated_at == "2026-01-06T00:00:00Z"
    assert change.confirmed_by.as_of == "2026-01-07T00:00:00Z"
    assert result.evidence_ready_at == "2026-01-08T12:00:00Z"
    assert result.change == change
    assert result.evidence_availability[0].observation.as_of == "2026-01-02T00:00:00Z"
    assert result.evidence_availability[0].available_at == available[earliest]
    assert result.to_v1_record() == {
        "schema_version": "1.0.0",
        "ring_id": "synthetic-ring",
        "estimated_at": "2026-01-06T00:00:00Z",
        "detected_at": recorded_at,
    }


def test_replay_without_detection_log_leaves_detection_time_unknown(confirmed_change):
    change, available = confirmed_change
    replay = estimate_emergence("synthetic-ring", change, available_at=available)
    assert replay.detected_at is None
    assert replay.evidence_ready_at == change.confirmed_by.as_of
    assert replay.estimated_at == change.evidence.first_shift.as_of
    with pytest.raises(ValueError, match="recorded detection time is required"):
        replay.to_v1_record()


def test_delayed_confirmation_time_is_checked_without_rounding(confirmed_change):
    change, available = confirmed_change
    late = "2026-01-07T00:00:00.123456789Z"
    available[change.confirmed_by.snapshot_id] = late
    with pytest.raises(ValueError, match="detection time precedes evidence availability"):
        estimate_emergence(
            "synthetic-ring", change, available_at=available,
            detected_at="2026-01-07T00:00:00.123456788Z",
        )
    result = estimate_emergence("synthetic-ring", change, available_at=available, detected_at=late)
    assert result.evidence_ready_at == result.to_v1_record()["detected_at"] == late


def test_missing_and_premature_baseline_availability_are_rejected(confirmed_change):
    change, available = confirmed_change
    baseline_id = change.evidence.baseline_snapshot_ids[0]
    del available[baseline_id]
    with pytest.raises(ValueError, match="missing evidence availability"):
        estimate_emergence("synthetic-ring", change, available_at=available)
    available[baseline_id] = "2026-01-01T23:59:59Z"
    with pytest.raises(ValueError, match="availability precedes cutoff"):
        estimate_emergence("synthetic-ring", change, available_at=available)


def test_rejects_claimed_detection_before_confirmation_even_when_onset_is_earlier(confirmed_change):
    change, available = confirmed_change
    with pytest.raises(ValueError, match="detection time precedes evidence availability"):
        estimate_emergence(
            "synthetic-ring", change, available_at=available, detected_at=change.evidence.first_shift.as_of
        )
    corrupted = replace(change, confirmed_by=replace(change.confirmed_by, as_of=change.evidence.previous.as_of))
    with pytest.raises(ValueError, match="cutoffs must advance"):
        estimate_emergence("synthetic-ring", corrupted, available_at=available)


def test_requires_valid_utc_timestamp_text(confirmed_change):
    change, available = confirmed_change
    with pytest.raises(ValidationError, match="date-time"):
        estimate_emergence(
            "synthetic-ring", change, available_at=available, detected_at="2026-02-30T00:00:00Z"
        )
    available[change.confirmed_by.snapshot_id] = "2026-01-07T00:00:00+00:00"
    with pytest.raises(ValidationError):
        estimate_emergence("synthetic-ring", change, available_at=available)
