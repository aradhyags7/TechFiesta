import json
from dataclasses import replace
from pathlib import Path

import pytest

from stratum_intelligence.genome.timing import ObservedTiming, compute_timing_descriptors
from stratum_intelligence.spectra.pipeline import run_spectra
from stratum_intelligence.spectra.temporal import HoldingLink, HoldingTimes


FIXTURE = Path(__file__).with_name("fixtures") / "spectra-inputs.json"


@pytest.fixture
def payload():
    return json.loads(FIXTURE.read_bytes())


def test_observed_gaps_do_not_substitute_for_missing_holding_links(payload):
    spectra = run_spectra(payload)
    result = compute_timing_descriptors(spectra)
    assert result.spectra is spectra
    assert result.observed == (ObservedTiming("INR", 2, 300, 300, 300, None, None),)
    assert [run.hypothesis.run_id for run in result.runs] == ["run-01", "run-02"]
    assert all(run.holding_by_currency == () for run in result.runs)


def _add_transfer(payload, tx_id, source, destination, currency, timestamp):
    payload["transactions"].append(payload["transactions"][0] | {
        "transaction_id": tx_id, "source_account_id": source, "destination_account_id": destination,
        "currency": currency, "timestamp": timestamp,
    })
    payload["graph"]["transaction_ids"].append(tx_id)


def _add_allocation(payload, run_id, alloc_id, tx_id, amount, currency="INR"):
    payload["allocations"].append(payload["allocations"][0] | {
        "run_id": run_id, "allocation_id": alloc_id, "transaction_id": tx_id,
        "amount_minor": amount, "currency": currency,
    })
    result = next(result for result in payload["results"] if result["run_id"] == run_id)
    result["allocation_ids"].append(alloc_id)


@pytest.mark.parametrize("timestamps,span,mean_gap,gap_deviation,burstiness", [
    (["10:00:00"], 0, None, None, None),
    (["10:00:00", "10:00:00", "10:00:00"], 0, 0, 0, None),
    (["10:00:00", "10:01:00", "10:02:00"], 120, 60, 0, -1),
    (["10:02:00", "10:00:00", "10:00:00"], 120, 60, 60, 0),
])
def test_observed_activity_and_burstiness(payload, timestamps, span, mean_gap, gap_deviation, burstiness):
    payload.update(requests=[], results=[], allocations=[], transactions=payload["transactions"][:1])
    payload["graph"]["transaction_ids"] = []
    for index, time in enumerate(timestamps):
        _add_transfer(payload, f"event-{index}", "A", "B", "INR", f"2026-01-01T{time}Z")
    # The original payment is outside the graph. Each listed internal payment counts once.
    result = compute_timing_descriptors(run_spectra(payload))
    observed, = result.observed
    assert observed.event_count == len(timestamps)
    assert observed.activity_span_seconds == span
    assert observed.mean_interarrival_seconds == observed.median_interarrival_seconds == mean_gap
    assert observed.interarrival_stddev_seconds == gap_deviation
    assert observed.burstiness == burstiness
    assert result.runs == ()


def test_weighted_holding_across_members_keeps_runs_and_currencies_separate(payload):
    payload["snapshot"]["as_of"] = payload["graph"]["as_of"] = "2026-01-01T10:15:00Z"
    payload["transactions"][1]["timestamp"] = "2026-01-01T10:10:00Z"
    payload["candidate_ring"]["account_ids"].append("C")
    payload["graph"]["account_ids"].append("D")
    _add_transfer(payload, "tail", "C", "D", "INR", "2026-01-01T10:15:00Z")
    _add_transfer(payload, "usd-in", "A", "B", "USD", "2026-01-01T10:01:00Z")
    _add_transfer(payload, "usd-out", "B", "C", "USD", "2026-01-01T10:01:00Z")
    _add_allocation(payload, "run-01", "al-tail", "tail", 55)
    _add_allocation(payload, "run-01", "al-usd-in", "usd-in", 10, "USD")
    _add_allocation(payload, "run-01", "al-usd-out", "usd-out", 10, "USD")
    _add_allocation(payload, "run-02", "al-02", "tx-02", 60)
    links = [
        HoldingLink("run-01", "al-01", "al-02", 20),
        HoldingLink("run-01", "al-02", "al-tail", 55),
        HoldingLink("run-01", "al-usd-in", "al-usd-out", 10),
        HoldingLink("run-02", "al-01", "al-02", 45),
    ]
    result = compute_timing_descriptors(run_spectra(payload, holding_links=links))
    assert [(row.currency, row.event_count) for row in result.observed] == [("INR", 3), ("USD", 2)]
    complete, partial = result.runs
    assert partial.hypothesis.budget_exhausted
    assert partial.hypothesis.evidence_ids == ("ev-02",)
    inr, usd = complete.holding_by_currency
    assert inr.currency == "INR"
    assert inr.timing == HoldingTimes(2, 75, 380, 300)
    assert inr.rapid_matched_minor == 55
    assert inr.rapid_matched_share == pytest.approx(55 / 75)
    assert [sample.account_id for sample in inr.samples] == ["B", "C"]
    assert [sample.link for sample in inr.samples] == links[:2]
    assert usd.currency == "USD"
    assert usd.timing == HoldingTimes(1, 10, 0, 0)
    assert usd.rapid_matched_share == 1
    partial_inr, = partial.holding_by_currency
    assert partial_inr.timing == HoldingTimes(1, 45, 600, 600)
    assert partial_inr.rapid_matched_share == 0
    assert compute_timing_descriptors(run_spectra(payload, holding_links=reversed(links))).runs == result.runs


def test_submicrosecond_gaps_are_preserved_and_rapid_cutoff_is_exact(payload):
    link = HoldingLink("run-01", "al-01", "al-02", 75)
    payload["transactions"][0]["timestamp"] = "2026-01-01T10:00:00.0000001Z"
    payload["transactions"][1]["timestamp"] = "2026-01-01T10:00:00.0000002Z"
    result = compute_timing_descriptors(run_spectra(payload, holding_links=[link]))
    observed, = result.observed
    assert observed.activity_span_seconds == pytest.approx(1e-7)
    assert observed.mean_interarrival_seconds == pytest.approx(1e-7)
    assert result.runs[0].holding_by_currency[0].timing.mean_seconds == pytest.approx(1e-7)

    cutoff = "2026-01-01T10:05:00.0000002Z"
    payload["snapshot"]["as_of"] = payload["graph"]["as_of"] = cutoff
    payload["transactions"][1]["timestamp"] = cutoff
    result = compute_timing_descriptors(run_spectra(payload, holding_links=[link]))
    assert result.runs[0].holding_by_currency[0].rapid_matched_minor == 0


def test_self_transfers_external_only_events_and_future_rows_are_excluded(payload):
    baseline = compute_timing_descriptors(run_spectra(payload))
    payload["graph"]["account_ids"].append("D")
    _add_transfer(payload, "self", "B", "B", "INR", "2026-01-01T10:02:00Z")
    _add_transfer(payload, "outside", "C", "D", "USD", "2026-01-01T10:03:00Z")
    _add_transfer(payload, "future", "B", "A", "INR", "2026-01-01T10:05:00.0000001Z")
    payload["graph"]["transaction_ids"].remove("future")
    payload["transactions"].reverse()
    assert compute_timing_descriptors(run_spectra(payload)).observed == baseline.observed
    payload["graph"]["transaction_ids"] = []
    payload.update(allocations=[], results=[], requests=[])
    assert compute_timing_descriptors(run_spectra(payload)).observed == ()


def test_unvalidated_holding_links_are_rejected_by_genome(payload):
    spectra = run_spectra(payload)
    invalid = replace(spectra, holding_links=(HoldingLink("run-01", "al-01", "al-02", 40),) * 2)
    with pytest.raises(ValueError, match="exceed an allocation"):
        compute_timing_descriptors(invalid)
