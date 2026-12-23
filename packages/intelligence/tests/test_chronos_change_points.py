import json
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

import pytest

from stratum_intelligence.chronos.change_points import (
    ChangePointConfig, _forwarding_counts, detect_change_points,
)
from stratum_intelligence.chronos.evolution import compute_evolution
from stratum_intelligence.chronos.intelligence import enrich_evolution
from stratum_intelligence.chronos.snapshots import daily_snapshot_records, prepare_snapshots
from stratum_intelligence.spectra.pipeline import run_spectra
from stratum_intelligence.spectra.temporal import HoldingLink


START = date(2026, 1, 2)
FIXTURE = Path(__file__).with_name("fixtures") / "spectra-inputs.json"


def _schedule(count):
    return daily_snapshot_records(START, START + timedelta(days=count - 1), prefix="changes")


def _evolution(counts, *, changing_counterparties=False, skip=()):
    transactions = [
        {
            "schema_version": "1.0.0",
            "dataset_id": "change-points",
            "transaction_id": f"tx-{i}-{j}",
            "source_account_id": f"source-{j}" if changing_counterparties else "A",
            "destination_account_id": "B",
            "amount_minor": 100,
            "currency": "INR",
            "timestamp": f"{START + timedelta(days=i - 1)}T12:00:00Z",
        }
        for i, count in enumerate(counts)
        for j in range(count)
    ]
    schedule = [record for i, record in enumerate(_schedule(len(counts))) if i not in skip]
    return compute_evolution(prepare_snapshots(transactions, schedule, window_days=1))


@pytest.mark.parametrize("counts", [
    [10] * 8,
    list(range(10, 26, 2)),
    [10, 11, 10, 11, 10, 11, 10, 11],
    [10, 13, 10, 13, 10, 13, 10, 13],
    [10, 10, 40, 40],
    [10] * 5 + [40, 10, 10, 10, 10, 10],
])
def test_no_confirmed_shift_for_stability_gradual_growth_short_history_or_spike(counts):
    assert detect_change_points(_evolution(counts)) == ()


def test_confirmed_shift_matches_abrupt_change_and_replays_without_future_data():
    counts = [10, 12, 14, 16, 18, 40, 42, 44]
    evolution = _evolution(counts)
    change, = detect_change_points(evolution)
    assert change.metric == "transaction_count"
    assert change.direction == "increase"
    assert change.evidence.typical_delta == 2
    assert change.evidence.threshold == 3
    assert change.evidence.initial_residual == 20
    assert change.evidence.baseline_snapshot_ids == tuple(
        item.snapshot.snapshot_id for item in evolution.snapshots[:5]
    )
    assert change.evidence.first_shift.as_of == "2026-01-07T00:00:00Z"
    assert change.confirmed_by.as_of == "2026-01-08T00:00:00Z"
    assert detect_change_points(_evolution(counts[:6])) == ()
    assert detect_change_points(_evolution(counts[:7])) == (change,)


def test_significant_drop_is_detected_and_floor_is_inclusive():
    change, = detect_change_points(_evolution([10] * 5 + [7, 7]))
    assert change.direction == "decrease"
    assert change.evidence.initial_residual == -3
    assert detect_change_points(_evolution([10] * 5 + [8, 8])) == ()


def test_detector_flags_counterparties_and_fan_in_with_transaction_growth():
    evolution = _evolution([2] * 5 + [8, 8], changing_counterparties=True)
    changes = detect_change_points(evolution)
    assert [change.metric for change in changes] == [
        "counterparty_pairs", "largest_fan_in", "transaction_count",
    ]
    assert all(change.evidence.initial_residual == 6 for change in changes)


def test_gap_interrupts_confirmation():
    counts = [10] * 5 + [20, 20, 20, 20]
    assert detect_change_points(_evolution(counts, skip=(6,))) == ()


def _intelligence(*, missing_link_at=None, partial=False):
    schedule = _schedule(7)
    transactions = []
    spectra = []
    selected = {}
    for i, snapshot in enumerate(schedule):
        fixture = json.loads(FIXTURE.read_bytes())
        fixture["snapshot"] = snapshot
        fixture["candidate_ring"]["snapshot_id"] = snapshot["snapshot_id"]
        if not partial:
            for key in ("requests", "results", "allocations"):
                fixture[key] = [row for row in fixture[key] if row["run_id"] == "run-01"]
        for key in ("requests", "results", "allocations"):
            for row in fixture[key]:
                row["run_id"] += f"-{i}"
                if key != "allocations":
                    row["snapshot_id"] = snapshot["snapshot_id"]
        day = START + timedelta(days=i - 1)
        for j, row in enumerate(fixture["transactions"]):
            row["transaction_id"] += f"-{i}"
            minute = "00" if j == 0 else ("10" if i < 5 else "05")
            row["timestamp"] = f"{day}T10:{minute}:00Z"
        for request in fixture["requests"]:
            request["seed_transaction_ids"] = [f"tx-01-{i}"]
        for allocation in fixture["allocations"]:
            allocation["transaction_id"] += f"-{i}"
        fixture["graph"].update(
            graph_id=snapshot["graph_id"],
            as_of=snapshot["as_of"],
            transaction_ids=[row["transaction_id"] for row in fixture["transactions"]],
        )
        transactions.extend(fixture["transactions"])
        link = HoldingLink(f"run-01-{i}", "al-01", "al-02", 75)
        spectra.append(run_spectra(fixture, holding_links=[] if i == missing_link_at else [link]))
        selected[snapshot["snapshot_id"]] = f"run-{'02' if partial else '01'}-{i}"
    evolution = compute_evolution(prepare_snapshots(transactions, schedule, window_days=1))
    return enrich_evolution(evolution, spectra), selected


def test_role_shares_and_verified_forwarding_use_snapshot_evidence_and_selected_run():
    intelligence, selected = _intelligence()
    config = ChangePointConfig(count_floor=1)
    changes = detect_change_points(intelligence, config=config, runs_by_snapshot=selected)
    forwarding = next(change for change in changes if change.metric == "verified_rapid_forwarding_accounts")
    assert forwarding.dimension == "INR"
    assert forwarding.evidence.previous.value == 0
    assert forwarding.evidence.first_shift.value == forwarding.confirmed_by.value == 1
    assert forwarding.evidence.first_shift.run_id == "run-01-5"
    assert forwarding.confirmed_by.run_id == "run-01-6"
    role = next(change for change in changes if change.dimension == "pass_through")
    assert role.evidence.first_shift.value == Fraction(1, 2)
    assert role.evidence.first_shift.run_id is None
    assert all(change.metric == "role_share" for change in detect_change_points(intelligence))


@pytest.mark.parametrize("partial,missing_link_at", [(False, 4), (True, None)])
def test_incomplete_or_missing_forwarding_evidence_cannot_establish_shift(partial, missing_link_at):
    intelligence, selected = _intelligence(partial=partial, missing_link_at=missing_link_at)
    changes = detect_change_points(
        intelligence, config=ChangePointConfig(count_floor=1), runs_by_snapshot=selected,
    )
    assert not any(change.metric == "verified_rapid_forwarding_accounts" for change in changes)


def test_verified_forwarding_before_window_does_not_count_as_current_activity():
    fixture = json.loads(FIXTURE.read_bytes())
    fixture["snapshot"]["as_of"] = fixture["graph"]["as_of"] = "2026-01-04T00:00:00Z"
    snapshots = prepare_snapshots(fixture["transactions"], [fixture["snapshot"]], window_days=1)
    spectra = run_spectra(fixture, holding_links=[HoldingLink("run-01", "al-01", "al-02", 75)])
    point, = enrich_evolution(compute_evolution(snapshots), [spectra]).snapshots
    assert any(row.behavior.participation.rapid_forwarded_minor for row in point.aegis.assessments)
    assert _forwarding_counts(point.metrics, point.aegis, "run-01") == {}


def test_validates_configuration_and_unknown_selected_runs():
    with pytest.raises(ValueError, match="minimum_deltas"):
        ChangePointConfig(history_deltas=2)
    with pytest.raises(ValueError, match="cadence"):
        ChangePointConfig(cadence=timedelta())
    intelligence, selected = _intelligence()
    with pytest.raises(ValueError, match="unknown snapshot"):
        detect_change_points(intelligence, runs_by_snapshot={"unknown": "run-01"})
    snapshot_id = next(iter(selected))
    with pytest.raises(ValueError, match="unknown AFCE run"):
        detect_change_points(intelligence, runs_by_snapshot=selected | {snapshot_id: "unknown"})
