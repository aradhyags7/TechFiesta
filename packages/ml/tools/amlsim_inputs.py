"""Build checked point-in-time feature and graph inputs for the AMLSim 24K benchmark."""

import argparse
import csv
import gzip
import io
import json
from collections import Counter
from dataclasses import asdict, replace
from itertools import chain, groupby

from amlsim_extract import DATASET_ID, external_path, file_info, json_line
from amlsim_labels import DAY, midnight, observation_day, read_jsonl
from stratum_ml.evaluation.preflight import summarize_split_coverage
from stratum_ml.features import FEATURE_NAMES, FEATURE_VERSION, AccountFeatureRow, build_account_features
from stratum_ml.graphs.account_graph import build_account_graph
from stratum_ml.graphs.snapshot import TransactionSnapshot, build_transaction_snapshot
from stratum_ml.training.split import AccountLabel, SplitBoundaries, build_chronological_split


DAY_ONLY_MISSING = frozenset({"median_forward_delay_minutes_7d", "minutes_since_last_activity"})
REQUIRED_TRANSFER_FIELDS = frozenset({
    "schema_version", "dataset_id", "transaction_id", "source_account_id", "destination_account_id",
    "amount_minor", "currency", "timestamp",
})
ALLOWED_TRANSFER_FIELDS = REQUIRED_TRANSFER_FIELDS | {"channel"}


def daily_ledger(path, accounts, currency, manifest):
    """Read one whole simulated day at a time, keeping stable transaction order."""
    days = manifest["daily_transfer_counts"]
    previous = None
    for timestamp, rows in groupby(read_jsonl(path), key=lambda row: row["timestamp"]):
        day = observation_day(timestamp)
        if (timestamp not in days or previous is not None and day <= previous
                or not manifest["observation_start"] <= timestamp < manifest["observation_end_exclusive"]):
            raise ValueError(f"Unexpected or out-of-order ledger day: {timestamp}")
        previous = day

        def verified_rows():
            for row in rows:
                if (not REQUIRED_TRANSFER_FIELDS <= row.keys() <= ALLOWED_TRANSFER_FIELDS
                        or row["currency"] != currency or not row["transaction_id"]
                        or row["source_account_id"] not in accounts or row["destination_account_id"] not in accounts
                        or type(row["amount_minor"]) is not int or not 0 < row["amount_minor"] <= 9_007_199_254_740_991):
                    raise ValueError(f"Invalid canonical transfer: {row.get('transaction_id')!r}")
                yield row

        block = build_transaction_snapshot(verified_rows(), snapshot_id=timestamp, dataset_id=DATASET_ID, as_of=timestamp)
        if len(block.transfers) != days[timestamp]:
            raise ValueError(f"Ledger counts disagree with the manifest on {timestamp}")
        yield day, block.transfers


def check_future_transfer(accounts, currency, cutoff, future_day):
    """Compare inputs before and after inserting a transfer from the first excluded day."""
    visible = {"schema_version": "1.0.0", "dataset_id": DATASET_ID, "transaction_id": "cutoff-visible",
               "source_account_id": accounts[0], "destination_account_id": accounts[1], "amount_minor": 1,
               "currency": currency, "timestamp": midnight(observation_day(cutoff[:10] + "T00:00:00Z"))}
    future = dict(visible, transaction_id="cutoff-future", amount_minor=1_000_000, timestamp=midnight(future_day))

    def materialize(ledger):
        snapshot = build_transaction_snapshot(ledger, snapshot_id="cutoff-probe", dataset_id=DATASET_ID, as_of=cutoff)
        features = build_account_features(snapshot, currency=currency, account_ids=accounts[:2])
        return features, build_account_graph(snapshot, features)

    if materialize([visible]) != materialize([visible, future]):
        raise ValueError(f"A future transfer changed the graph or features at {cutoff}")


def mask_day_only_features(batch):
    rows = tuple(AccountFeatureRow(row.account_id, tuple(
        None if name in DAY_ONLY_MISSING else value
        for name, value in zip(FEATURE_NAMES, row.values, strict=True)
    )) for row in batch.rows)
    return replace(batch, rows=rows)


def audit_feature_windows(features, cutoff_day, daily_counts, daily_amounts):
    days = [cutoff_day - offset * DAY for offset in range(7)]
    expected = {"in_count_24h": daily_counts[cutoff_day], "out_count_24h": daily_counts[cutoff_day],
                "in_count_7d": sum(daily_counts[day] for day in days),
                "out_count_7d": sum(daily_counts[day] for day in days),
                "in_amount_minor_7d": sum(daily_amounts[day] for day in days),
                "out_amount_minor_7d": sum(daily_amounts[day] for day in days)}
    for name, total in expected.items():
        index = FEATURE_NAMES.index(name)
        if sum(row.values[index] for row in features.rows) != total:
            raise ValueError(f"Feature total disagrees with the ledger at {features.as_of}: {name}")


def write_snapshot(directory, features, graph, cutoff_day, account_ids, daily_counts):
    feature_path = directory / "features.jsonl"
    edge_path = directory / "edges.csv.gz"
    directory.mkdir()
    with feature_path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in features.rows:
            json_line(handle, asdict(row))
    if graph.account_ids != account_ids or len(graph.transfers) != sum(daily_counts.values()):
        raise ValueError(f"Graph roster or observed edge count disagrees at {features.as_of}")
    connected = set()
    last_visible = midnight(cutoff_day)
    with edge_path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=1,
                                                   mtime=0) as zipped, io.TextIOWrapper(
        zipped, encoding="utf-8", newline=""
    ) as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("source_index", "destination_index", "transaction_id"))
        for source, destination, transfer in zip(*graph.forward_edge_index, graph.transfers, strict=True):
            if (transfer.timestamp > last_visible or transfer.source_account_id != account_ids[source]
                    or transfer.destination_account_id != account_ids[destination]):
                raise ValueError(f"Future or misaligned graph edge: {transfer.transaction_id}")
            connected.update((source, destination))
            writer.writerow((source, destination, transfer.transaction_id))
    return {"features": file_info(feature_path), "edges": file_info(edge_path),
            "accounts": len(account_ids), "isolated_accounts": len(account_ids) - len(connected),
            "edges_count": len(graph.transfers),
            "latest_transfer_day": graph.transfers[-1].timestamp if graph.transfers else None}


def verify_labels(label_dir, plan, feature_batches):
    path = label_dir / "account-labels.jsonl"
    if file_info(path) != plan["artifacts"][path.name]:
        raise ValueError("Label sidecar does not match the split plan")
    planned = {row["snapshot_id"]: row for row in plan["snapshots"]}
    cutoff_by_snapshot = {batch.snapshot_id: batch.as_of for batch in feature_batches}
    labels = {}
    for row in read_jsonl(path):
        label = AccountLabel(**row)
        key = label.snapshot_id, label.account_id
        if (key in labels or label.snapshot_id not in cutoff_by_snapshot
                or not cutoff_by_snapshot[label.snapshot_id] < label.available_at < planned[label.snapshot_id]["freeze"]):
            raise ValueError(f"Duplicate, unplanned, or out-of-window label: {key}")
        labels[key] = label
    split = build_chronological_split(feature_batches, labels.values(), boundaries=SplitBoundaries(**plan["boundaries"]))
    coverage = summarize_split_coverage(split)
    for name in ("train", "validation", "test"):
        checked = Counter()
        for example in getattr(split, name).examples:
            key = example.snapshot_id, example.features.account_id
            if (planned[example.snapshot_id]["partition"] != name or example.label is None
                    or labels.pop(key) != example.label):
                raise ValueError(f"Sidecar label failed to join to its point-in-time inputs: {key}")
            checked[example.label.status] += 1
        if checked != Counter(plan["coverage"][name]):
            raise ValueError(f"{name} joined label counts differ from the split plan")
    if labels:
        raise ValueError("Some sidecar labels have no matched point-in-time inputs")
    return coverage


def export(extract, label_dir, output):
    extract_manifest = extract / "manifest.json"
    split_plan = label_dir / "split-plan.json"
    manifest = json.loads(extract_manifest.read_bytes())
    plan = json.loads(split_plan.read_bytes())
    if (manifest["dataset_id"], manifest["mode"], manifest["timestamp_precision"]) != (DATASET_ID, "synthetic", "day"):
        raise ValueError("Expected the AMLSim 24K synthetic day-level extract")
    if file_info(extract_manifest)["sha256"] != plan["source_manifest_sha256"]:
        raise ValueError("Split plan does not reference this extract")
    for name in ("accounts.jsonl", "transactions.jsonl"):
        if file_info(extract / name) != manifest["artifacts"][name]:
            raise ValueError(f"Extract artifact does not match its manifest: {name}")
    account_ids = tuple(sorted(row["account_id"] for row in read_jsonl(extract / "accounts.jsonl")))
    accounts = set(account_ids)
    if len(account_ids) != manifest["counts"]["accounts"] or len(accounts) != len(account_ids):
        raise ValueError("Unexpected AMLSim account roster")
    cutoffs = [entry["as_of"] for entry in plan["snapshots"]]
    snapshot_ids = [entry["snapshot_id"] for entry in plan["snapshots"]]
    if not cutoffs or cutoffs != sorted(set(cutoffs)) or len(set(snapshot_ids)) != len(cutoffs):
        raise ValueError("Snapshot cutoffs must be ordered and snapshot IDs must be unique")

    if output.exists():
        raise FileExistsError(output)
    stage = output.with_name(output.name + ".incomplete")
    stage.mkdir()
    currency = manifest["currency"]
    blocks = iter(daily_ledger(extract / "transactions.jsonl", accounts, currency, manifest))
    pending = next(blocks, None)
    daily_counts, daily_amounts = Counter(), Counter()
    history, feature_batches, outputs = [], [], []
    for entry in plan["snapshots"]:
        snapshot_id, cutoff = entry["snapshot_id"], entry["as_of"]
        cutoff_day = observation_day(cutoff[:10] + "T00:00:00Z")
        if cutoff != f"{cutoff_day.isoformat()}T23:59:59Z" or snapshot_id != f"{DATASET_ID}-{cutoff_day.isoformat()}":
            raise ValueError(f"Unexpected AMLSim snapshot ID or end-of-day cutoff: {snapshot_id}, {cutoff}")
        while pending is not None and pending[0] <= cutoff_day:
            day, transfers = pending
            daily_counts[day] = len(transfers)
            daily_amounts[day] = sum(transfer.amount_minor for transfer in transfers)
            history.extend(transfers)
            pending = next(blocks, None)
        if pending is None:
            raise ValueError(f"Expected a later ledger day after {cutoff} for the leakage check")
        check_future_transfer(account_ids, currency, cutoff, pending[0])
        snapshot = TransactionSnapshot(snapshot_id, DATASET_ID, cutoff, tuple(history))
        batch = mask_day_only_features(build_account_features(snapshot, currency=currency, account_ids=account_ids))
        audit_feature_windows(batch, cutoff_day, daily_counts, daily_amounts)
        graph = build_account_graph(snapshot, batch)
        summary = write_snapshot(stage / snapshot_id, batch, graph, cutoff_day, account_ids, daily_counts)
        outputs.append({"snapshot_id": snapshot_id, "as_of": cutoff, "partition": entry["partition"], **summary})
        feature_batches.append(batch)
        print(f"{snapshot_id}: {summary['accounts']} accounts, {summary['edges_count']} observed directed edges", flush=True)
        del snapshot, graph

    # Finish validating the source days outside the feature cutoffs before joining any labels.
    for day, transfers in chain((pending,), blocks):
        daily_counts[day] = len(transfers)
    if {midnight(day): count for day, count in daily_counts.items()} != manifest["daily_transfer_counts"]:
        raise ValueError("The source ledger does not cover all days in the extract manifest")
    coverage = verify_labels(label_dir, plan, feature_batches)
    report = {
        "dataset_id": DATASET_ID, "dataset_version": manifest["dataset_version"], "currency": currency,
        "source_extract_sha256": file_info(extract_manifest)["sha256"],
        "source_split_plan_sha256": file_info(split_plan)["sha256"], "feature_version": FEATURE_VERSION,
        "feature_names": FEATURE_NAMES, "day_only_missing": sorted(DAY_ONLY_MISSING),
        "source_transaction_sha256": manifest["artifacts"]["transactions.jsonl"]["sha256"],
        "checks": {"future_transfer_probes": len(outputs), "feature_window_total_checks": 6 * len(outputs),
                   "source_transactions": sum(daily_counts.values())},
        "split_coverage": asdict(coverage), "snapshots": outputs,
    }
    (stage / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    stage.rename(output)
    print(f"Wrote {output / 'manifest.json'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extract", type=external_path)
    parser.add_argument("label_dir", type=external_path)
    parser.add_argument("output", type=external_path)
    args = parser.parse_args()
    export(args.extract, args.label_dir, args.output)


if __name__ == "__main__":
    main()
