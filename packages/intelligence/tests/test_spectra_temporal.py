import json
from dataclasses import replace
from pathlib import Path

import pytest

from stratum_intelligence.spectra.inputs import AttributedTransfer, load_spectra_inputs
from stratum_intelligence.spectra.temporal import (
    HoldingLink,
    HoldingTimes,
    TemporalFeatures,
    compute_temporal_features,
)


@pytest.fixture
def payload():
    fixture = Path(__file__).with_name("fixtures") / "spectra-inputs.json"
    return json.loads(fixture.read_bytes())


def test_observed_timing_does_not_infer_holding_from_overlapping_runs(payload):
    features = compute_temporal_features(load_spectra_inputs(**payload))

    assert features["A"] == TemporalFeatures(1, 0, None, None, {"run-01": {}, "run-02": {}})
    assert features["B"] == TemporalFeatures(2, 300, 300, 300, {"run-01": {}, "run-02": {}})


def test_holding_is_weighted_by_matched_amount_within_one_run(payload):
    short = payload["transactions"][1] | {
        "transaction_id": "tx-03",
        "timestamp": "2026-01-01T10:01:00Z",
    }
    payload["transactions"].append(short)
    payload["graph"]["transaction_ids"].append("tx-03")
    payload["results"][1]["allocation_ids"].append("al-03")
    payload["allocations"].append(payload["allocations"][1] | {
        "allocation_id": "al-03",
        "transaction_id": "tx-03",
    })
    inputs = load_spectra_inputs(**payload)

    features = compute_temporal_features(
        inputs,
        holding_links=[
            HoldingLink("run-01", "al-01", "al-02", 20),
            HoldingLink("run-01", "al-01", "al-03", 40),
        ],
    )

    center = features["B"]
    assert center.observed_event_count == 3
    assert center.activity_span_seconds == 300
    assert center.mean_interarrival_seconds == center.median_interarrival_seconds == 150
    assert center.holding_by_run == {
        "run-01": {"INR": HoldingTimes(2, 60, 140, 60)},
        "run-02": {},
    }


def test_future_transfers_and_holding_links_leave_earlier_features_unchanged(payload):
    inputs = load_spectra_inputs(**payload)
    original_run, other_run = inputs.hypotheses
    future = replace(
        inputs.observed_transfers[-1],
        transaction_id="tx-future",
        timestamp="2026-01-01T10:05:00.0000001Z",
    )
    future_allocation = AttributedTransfer("al-future", future, 75)
    later = replace(
        inputs,
        observed_transfers=(*inputs.observed_transfers, future),
        hypotheses=(
            replace(original_run, allocations=(*original_run.allocations, future_allocation)),
            other_run,
        ),
    )
    existing = HoldingLink("run-01", "al-01", "al-02", 75)

    assert compute_temporal_features(
        later,
        holding_links=[existing, HoldingLink("run-01", "al-01", "al-future", 75)],
    ) == compute_temporal_features(inputs, holding_links=[existing])
    assert compute_temporal_features(
        replace(later, as_of=future.timestamp)
    )["B"].observed_event_count == 3


def test_submicrosecond_distinct_events_retain_their_elapsed_time(payload):
    payload["transactions"][0]["timestamp"] = "2026-01-01T10:00:00.0000001Z"
    payload["transactions"][1]["timestamp"] = "2026-01-01T10:00:00.0000002Z"
    features = compute_temporal_features(
        load_spectra_inputs(**payload),
        holding_links=[HoldingLink("run-01", "al-01", "al-02", 75)],
    )

    assert features["B"].activity_span_seconds == pytest.approx(1e-7)
    assert features["B"].mean_interarrival_seconds == pytest.approx(1e-7)
    assert features["B"].holding_by_run["run-01"]["INR"].mean_seconds == pytest.approx(1e-7)


@pytest.mark.parametrize(
    ("links", "message"),
    [
        ([HoldingLink("run-02", "al-01", "al-02", 20)], "missing allocation in run"),
        ([HoldingLink("run-01", "al-02", "al-01", 20)], "one account"),
        ([HoldingLink("run-01", "al-01", "al-02", 0)], "positive integer"),
        ([HoldingLink("run-01", "al-01", "al-02", 40)] * 2, "exceed an allocation"),
    ],
)
def test_rejects_invalid_holding_links(payload, links, message):
    with pytest.raises(ValueError, match=message):
        compute_temporal_features(load_spectra_inputs(**payload), holding_links=links)


def test_rejects_link_across_currencies(payload):
    payload["transactions"][1]["currency"] = "USD"
    payload["allocations"][1]["currency"] = "USD"
    with pytest.raises(ValueError, match="share one currency"):
        compute_temporal_features(
            load_spectra_inputs(**payload),
            holding_links=[HoldingLink("run-01", "al-01", "al-02", 20)],
        )


def test_rejects_outgoing_event_that_precedes_its_linked_incoming_event(payload):
    payload["transactions"][1]["timestamp"] = "2026-01-01T09:59:00Z"
    with pytest.raises(ValueError, match="precedes its incoming"):
        compute_temporal_features(
            load_spectra_inputs(**payload),
            holding_links=[HoldingLink("run-01", "al-01", "al-02", 20)],
        )


def test_no_observations_have_unknown_timing(payload):
    payload["graph"]["transaction_ids"] = []
    payload.update(requests=[], results=[], allocations=[])

    features = compute_temporal_features(load_spectra_inputs(**payload))

    assert features["A"] == TemporalFeatures(0, None, None, None, {})
    assert features["B"] == TemporalFeatures(0, None, None, None, {})
