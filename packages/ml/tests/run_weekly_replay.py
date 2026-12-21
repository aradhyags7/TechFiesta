"""Check weekly Chronos replay and retrospective PELT against planted activity shifts."""

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase

import numpy as np
import ruptures

from stratum_intelligence.chronos.change_points import ChangePointConfig
from stratum_intelligence.chronos.lineage import CommunityRef
from stratum_intelligence.chronos.snapshots import prepare_snapshots
from stratum_intelligence.chronos.timeline import RecordedDetection, run_chronos


WEEK = timedelta(days=7)
BASE = datetime(2026, 1, 5, tzinfo=timezone.utc)
TRUTH_PATH = Path(__file__).with_name("fixtures") / "weekly_replay_truth.json"


def utc(value):
    return value.isoformat().replace("+00:00", "Z")


def weekly_inputs(name, start_week):
    snapshots, candidates, transactions = [], [], []
    for week in range(10):
        start = BASE + week * WEEK
        cutoff = utc(start + WEEK)
        snapshot_id = f"{name}-week-{week + 1:02}"
        snapshots.append({"schema_version": "1.0.0", "snapshot_id": snapshot_id,
                          "graph_id": f"graph-{snapshot_id}", "as_of": cutoff})
        candidates.append({"schema_version": "1.0.0", "snapshot_id": snapshot_id,
                           "ring_id": f"candidate-{snapshot_id}", "account_ids": ["A", "B", "C"], "score": 0.5})
        blocks = [(start + timedelta(hours=12), "baseline")]
        if start_week is not None and week >= start_week:
            blocks.append((start + timedelta(days=2, hours=12), "planted"))
        for block_start, block in blocks:
            for offset in range(10):
                source, destination = (("A", "B"), ("B", "C"))[offset % 2]
                transactions.append({
                    "schema_version": "1.0.0", "dataset_id": f"weekly-{name}",
                    "transaction_id": f"{name}-{week:02}-{block}-{offset}",
                    "source_account_id": source, "destination_account_id": destination,
                    "timestamp": utc(block_start + timedelta(minutes=offset)), "amount_minor": 1000, "currency": "USD",
                })
    return transactions, snapshots, candidates


def build_timeline(transactions, snapshots, candidates, check):
    windows = prepare_snapshots(transactions, snapshots, window_days=7)
    cadence = ChangePointConfig(cadence=WEEK)
    anchor = CommunityRef(snapshots[0]["snapshot_id"], candidates[0]["ring_id"])
    available = {
        row["snapshot_id"]: utc(datetime.fromisoformat(row["as_of"]) + timedelta(hours=1))
        for row in snapshots
    }
    retrospective = run_chronos(windows, candidates, anchor=anchor, change_config=cadence)
    detections = []
    for point in retrospective.change_points:
        confirmation_id = point.confirmed_by.snapshot_id
        before = next(index for index, item in enumerate(windows) if item.snapshot_id == confirmation_id)
        prefix = run_chronos(windows[:before], candidates[:before], anchor=anchor, change_config=cadence)
        key = (point.metric, point.dimension, point.evidence.first_shift.snapshot_id)
        check.assertNotIn(key, [
            (prior.metric, prior.dimension, prior.evidence.first_shift.snapshot_id) for prior in prefix.change_points
        ])
        detections.append(RecordedDetection(point.metric, point.dimension, confirmation_id, available[confirmation_id]))

    timeline = run_chronos(
        windows, candidates, anchor=anchor, change_config=cadence, available_at=available, detections=detections
    )
    return windows, timeline


def evaluate_case(name, start_week, check):
    transactions, snapshots, candidates = weekly_inputs(name, start_week)
    windows, timeline = build_timeline(transactions, snapshots, candidates, check)
    record = timeline.timeline_record()
    check.assertEqual(record["snapshot_ids"], [row["snapshot_id"] for row in snapshots])
    counts = [len(window.observed_transfers) for window in windows]
    visible = [tx.transaction_id for window in windows for tx in window.observed_transfers]
    check.assertCountEqual(visible, [row["transaction_id"] for row in transactions])
    boundaries = ruptures.Pelt(model="l2", min_size=2, jump=1).fit(np.asarray(counts, dtype=float)).predict(pen=12)
    check.assertEqual(boundaries[-1], len(windows))
    indices = boundaries[:-1]
    changes = [point for point in timeline.change_points if point.metric == "transaction_count"]
    emergence = timeline.emergence_records()
    return {
        "case": name, "timeline": record, "weekly_counts": counts,
        "weekly_cutoffs": [row["as_of"] for row in snapshots],
        "planted_start": next((tx["timestamp"] for tx in transactions if "-planted-" in tx["transaction_id"]), None),
        "chronos_shifts": [point.evidence.first_shift.as_of for point in changes],
        "confirmation_cutoffs": [point.confirmed_by.as_of for point in changes],
        "emergence": emergence,
        "pelt_indices": indices, "pelt_cutoffs": [windows[index].as_of for index in indices],
    }


def run(report):
    check = TestCase()
    results = [evaluate_case(name, onset, check) for name, onset in (("early", 4), ("late", 6), ("steady", None))]
    truth = json.loads(TRUTH_PATH.read_text(encoding="utf-8"))
    for result in results:
        expected = truth[result["case"]]
        check.assertEqual(result["planted_start"], expected["planted_start"])
        check.assertEqual(result["chronos_shifts"], [expected["first_shift"]] if expected["first_shift"] else [])
        check.assertEqual(result["confirmation_cutoffs"], [expected["confirmation"]] if expected["confirmation"] else [])
        check.assertEqual(result["pelt_indices"], [expected["pelt_index"]] if expected["pelt_index"] is not None else [])
        check.assertEqual(result["pelt_cutoffs"], result["chronos_shifts"])
        check.assertEqual(len(result["emergence"]), int(expected["first_shift"] is not None))
        if result["emergence"]:
            onset = datetime.fromisoformat(expected["planted_start"])
            cutoff = datetime.fromisoformat(result["chronos_shifts"][0])
            result["cutoff_lag_hours"] = (cutoff - onset).total_seconds() / 3600
        print(json.dumps(result))
    if report is not None:
        with report.open("x", encoding="utf-8") as handle:
            json.dump({"mode": "synthetic_weekly_replay", "cases": results}, handle, indent=2)
            handle.write("\n")
        print(f"Wrote weekly replay report to {report}")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Write a local JSON replay report")
    run(parser.parse_args().report)
