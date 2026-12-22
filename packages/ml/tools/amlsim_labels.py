"""Build the AMLSim 24K account outcome sidecar and audit its label freezes."""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta

from amlsim_extract import DATASET_ID, csv_rows, external_path, file_info, json_line
from stratum_ml.features import FEATURE_NAMES, FEATURE_VERSION, AccountFeatureBatch, AccountFeatureRow
from stratum_ml.training.split import AccountLabel, SplitBoundaries, build_chronological_split


DAY = timedelta(days=1)
HORIZON = timedelta(days=7)
POLICY = "amlsim-next-seven-days-sar-participation-v1"


@dataclass(frozen=True, slots=True)
class OutcomeWindow:
    partition: str
    snapshot_id: str
    as_of: str
    start: date
    end: date
    freeze: date


def midnight(day):
    return f"{day.isoformat()}T00:00:00Z"


def observation_day(timestamp):
    day = date.fromisoformat(timestamp[:10])
    if timestamp != midnight(day):
        raise ValueError(f"Expected an AMLSim day marker, got {timestamp!r}")
    return day


def build_plan(start, end):
    validation_start, test_start = (start + weeks for weeks in (timedelta(days=36), timedelta(days=57)))
    boundaries = SplitBoundaries(midnight(validation_start), midnight(test_start), midnight(end))
    windows = []
    for partition, offsets, freeze in (
        ("train", (14, 21, 28), validation_start),
        ("validation", (42, 49), test_start),
        ("test", (63, 70, 77), end),
    ):
        for offset in offsets:
            first = start + timedelta(days=offset)
            last_observed = first - DAY
            window = OutcomeWindow(partition, f"{DATASET_ID}-{last_observed.isoformat()}",
                                   f"{last_observed.isoformat()}T23:59:59Z", first, first + HORIZON, freeze)
            if not window.end < freeze:
                raise ValueError(f"Outcome window does not mature strictly before its freeze: {window.snapshot_id}")
            if windows and window.start < windows[-1].end:
                raise ValueError("Outcome windows must not overlap")
            windows.append(window)
    return windows, boundaries


def read_jsonl(path):
    with path.open("rb") as handle:
        for line in handle:
            yield json.loads(line)


def check_source_rejections(raw_log, extraction, manifest):
    expected = manifest["source_sha256"][f"outputs/{DATASET_ID}/tx_log.csv"]
    if file_info(raw_log)["sha256"] != expected:
        raise ValueError("Raw transaction log does not match the extract manifest")
    rejected = {row["source_record"] for row in read_jsonl(extraction / "rejected-rows.jsonl")}
    checked = 0
    for ordinal, row in enumerate(csv_rows(raw_log), start=1):
        if ordinal in rejected:
            if row["isSAR"] != "0" or row["alertID"] != "-1":
                raise ValueError(f"Excluded source record {ordinal} may invalidate negative outcomes")
            checked += 1
    if checked != len(rejected):
        raise ValueError("Excluded source record references do not resolve")
    return checked


def collect_history(extraction, account_ids, windows, start, end, currency):
    sar_events = {}
    for row in read_jsonl(extraction / "truth" / "alert-transactions.jsonl"):
        tx_id = row["transaction_id"]
        if tx_id in sar_events or row["dataset_id"] != DATASET_ID:
            raise ValueError(f"Duplicated or foreign alert transaction: {tx_id}")
        sar_events[tx_id] = row["alert_id"] if row["is_sar"] else None
    window_by_day = {
        window.start + timedelta(days=offset): window.snapshot_id
        for window in windows for offset in range(HORIZON.days)
    }
    first_activity = {}
    first_outcome = defaultdict(dict)
    counts = Counter()
    for row in read_jsonl(extraction / "transactions.jsonl"):
        day = observation_day(row["timestamp"])
        account_pair = row["source_account_id"], row["destination_account_id"]
        if (row["dataset_id"] != DATASET_ID or row["currency"] != currency or not start <= day < end
                or not all(account in account_ids for account in account_pair)):
            raise ValueError(f"Invalid transaction context: {row['transaction_id']}")
        counts["transfer_rows"] += 1
        for account in account_pair:
            first_activity[account] = min(first_activity.get(account, day), day)
        tx_id = row["transaction_id"]
        alert_id = sar_events.pop(tx_id, None)
        if alert_id is None:
            continue
        snapshot_id = window_by_day.get(day)
        if snapshot_id is None:
            counts["sar_events_outside_outcome_windows"] += 1
            continue
        # Break ties for evidence selection only. The simulator does not give within-day causality.
        evidence = day, tx_id, alert_id
        for account in account_pair:
            previous = first_outcome[snapshot_id].get(account, evidence)
            first_outcome[snapshot_id][account] = min(previous, evidence)
    if sar_events:
        raise ValueError("Alert references do not resolve to observed transfers")
    return first_activity, first_outcome, counts


def choose_label(window, first_day, evidence):
    if first_day is None or first_day >= window.start:
        return "unknown", midnight(window.start), "no_prior_observed_transfer"
    if evidence is None:
        return "confirmed_negative", midnight(window.end), "no_tagged_transfer_in_closed_window"
    if not window.start <= evidence[0] < window.end:
        raise ValueError("Positive evidence lies outside its outcome window")
    return "confirmed_positive", midnight(evidence[0] + DAY), "tagged_transfer_in_window"


def audit_split(labels, accounts, currency, windows, boundaries):
    # Use roster-only batches to test joins and label freezes without computing features or training.
    rows = tuple(AccountFeatureRow(account, (None,) * len(FEATURE_NAMES)) for account in accounts)
    batches = [AccountFeatureBatch(DATASET_ID, w.snapshot_id, w.as_of, currency, FEATURE_VERSION, rows) for w in windows]
    actual = build_chronological_split(batches, labels, boundaries=boundaries)
    expected = {(label.snapshot_id, label.account_id): label for label in labels}
    by_snapshot = {w.snapshot_id: w for w in windows}
    counts = {}
    targets = {"confirmed_positive": 1, "confirmed_negative": 0, "unknown": None}
    for name in ("train", "validation", "test"):
        counts[name] = Counter()
        for example in getattr(actual, name).examples:
            window = by_snapshot[example.snapshot_id]
            label = expected.pop((example.snapshot_id, example.features.account_id))
            if (window.partition != name or example.label != label or example.target != targets[label.status]
                    or not window.as_of < label.available_at < midnight(window.freeze)):
                raise ValueError(f"Label, outcome or freeze mismatch in {example.snapshot_id}")
            counts[name][label.status] += 1
        if not all(counts[name][status] for status in ("confirmed_positive", "confirmed_negative")):
            raise ValueError(f"No usable two-class comparison in {name}")
    if expected:
        raise ValueError("Some exported labels were not selected by the chronological split")

    # Exercise strictly exclusive boundaries on every cohort with an otherwise valid test label.
    for window, batch in zip(windows, batches, strict=True):
        row = batch.rows[0]
        probe = AccountLabel(DATASET_ID, window.snapshot_id, row.account_id, midnight(window.freeze), "confirmed_positive")
        one_row = replace(batch, rows=(row,))
        valid = replace(probe, available_at=midnight(window.freeze - DAY))
        for late in (probe, replace(probe, available_at=midnight(window.freeze + DAY))):
            dropped = build_chronological_split([one_row], [late], boundaries=boundaries)
            kept = build_chronological_split([one_row], [valid, late], boundaries=boundaries)
            if (getattr(dropped, window.partition).examples[0].label is not None
                    or getattr(kept, window.partition).examples[0].label != valid):
                raise ValueError(f"Late label entered the {window.partition} cohort")
    return counts


def export(extraction, raw_log, output):
    manifest_path = extraction / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    if (manifest["mode"], manifest["dataset_id"], manifest["dataset_version"], manifest["timestamp_precision"]) != (
        "synthetic", DATASET_ID, "1.0.0", "day"
    ):
        raise ValueError("Expected the AMLSim 24K v1 synthetic extract")
    for name in ("accounts.jsonl", "transactions.jsonl", "rejected-rows.jsonl", "truth/alert-transactions.jsonl"):
        if file_info(extraction / name) != manifest["artifacts"][name]:
            raise ValueError(f"Extract artifact does not match its manifest: {name}")
    rejected_count = check_source_rejections(raw_log, extraction, manifest)
    accounts = sorted(row["account_id"] for row in read_jsonl(extraction / "accounts.jsonl"))
    if len(accounts) != len(set(accounts)) or len(accounts) != manifest["counts"]["accounts"]:
        raise ValueError("Unexpected AMLSim account roster")
    start = observation_day(manifest["observation_start"])
    end = observation_day(manifest["observation_end_exclusive"])
    windows, boundaries = build_plan(start, end)
    currency = manifest["currency"]
    first_activity, first_outcome, checks = collect_history(extraction, set(accounts), windows, start, end, currency)

    labels = []
    if output.exists():
        raise FileExistsError(output)
    stage = output.with_name(output.name + ".incomplete")
    stage.mkdir()
    sidecar = stage / "account-labels.jsonl"
    provenance = stage / "label-provenance.jsonl"
    with sidecar.open("w", encoding="utf-8", newline="\n") as records, (
        provenance.open("w", encoding="utf-8", newline="\n")
    ) as audit:
        for window in windows:
            for account in accounts:
                evidence = first_outcome[window.snapshot_id].get(account)
                status, availability, reason = choose_label(window, first_activity.get(account), evidence)
                label = AccountLabel(DATASET_ID, window.snapshot_id, account, availability, status)
                json_line(records, asdict(label))
                labels.append(label)
                proof = {"dataset_id": DATASET_ID, "snapshot_id": window.snapshot_id, "account_id": account,
                         "policy": POLICY, "reason": reason}
                if status == "confirmed_positive":
                    day, tx_id, alert_id = evidence
                    proof.update(event_day=midnight(day), transaction_id=tx_id, alert_id=alert_id)
                json_line(audit, proof)

    summary = audit_split(labels, accounts, currency, windows, boundaries)
    plan = {
        "dataset_id": DATASET_ID, "dataset_version": manifest["dataset_version"], "policy": POLICY,
        "label_horizon_days": HORIZON.days, "boundaries": asdict(boundaries),
        "snapshots": [dict(asdict(w), start=midnight(w.start), end=midnight(w.end), freeze=midnight(w.freeze))
                      for w in windows],
        "coverage": summary, "source_manifest_sha256": file_info(manifest_path)["sha256"],
        "checks": {**checks, "excluded_source_rows_without_alert_context": rejected_count,
                   "exclusive_freeze_probes": 2 * len(windows)},
        "artifacts": {path.name: file_info(path) for path in (sidecar, provenance)},
    }
    (stage / "split-plan.json").write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    stage.rename(output)
    print(json.dumps(summary))
    print(f"Wrote {output / 'split-plan.json'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extraction", type=external_path)
    parser.add_argument("raw_log", type=external_path)
    parser.add_argument("output", type=external_path)
    args = parser.parse_args()
    export(args.extraction, args.raw_log, args.output)


if __name__ == "__main__":
    main()
