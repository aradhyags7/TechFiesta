"""Fit and compare LightGBM and GraphSAGE on the frozen AMLSim 24K inputs."""

import argparse
import csv
import gzip
import json
import platform
from dataclasses import asdict
from importlib.metadata import version

from amlsim_extract import DATASET_ID, external_path, file_info
from amlsim_inputs import daily_ledger
from amlsim_labels import midnight, read_jsonl
from stratum_ml.evaluation.benchmark import run_graph_benchmark
from stratum_ml.features import FEATURE_NAMES, FEATURE_VERSION, AccountFeatureBatch, AccountFeatureRow
from stratum_ml.graphs.account_graph import AccountGraph
from stratum_ml.training.graphsage import GraphSAGEConfig
from stratum_ml.training.split import AccountLabel, SplitBoundaries


def checked_file(path, expected):
    if file_info(path) != expected:
        raise ValueError(f"Artifact does not match its manifest: {path}")
    return path


def graph_loader(blocks, edge_files, snapshots):
    """Resolve each frozen edge list against the canonical ledger as the cutoff advances."""
    history = []
    pending = next(blocks, None)
    previous = ""

    def load(batch):
        nonlocal pending, previous
        if batch.as_of <= previous:
            raise ValueError("Frozen graphs must be loaded in chronological order")
        previous = batch.as_of
        while pending is not None and midnight(pending[0]) <= batch.as_of:
            history.extend(pending[1])
            pending = next(blocks, None)
        indices = {row.account_id: index for index, row in enumerate(batch.rows)}
        sources, destinations = [], []
        with gzip.open(edge_files[batch.snapshot_id], "rt", encoding="utf-8", newline="") as handle:
            rows = csv.reader(handle)
            if next(rows, None) != ["source_index", "destination_index", "transaction_id"]:
                raise ValueError(f"Unexpected edge columns in {batch.snapshot_id}")
            for (source, destination, tx_id), transfer in zip(rows, history, strict=True):
                src, dest = int(source), int(destination)
                if (tx_id != transfer.transaction_id or transfer.timestamp > batch.as_of
                        or src != indices[transfer.source_account_id] or dest != indices[transfer.destination_account_id]):
                    raise ValueError(f"Frozen edge does not match the visible ledger: {batch.snapshot_id} / {tx_id}")
                sources.append(src)
                destinations.append(dest)
        if len(sources) != snapshots[batch.snapshot_id]["edges_count"]:
            raise ValueError(f"Unexpected edge count in {batch.snapshot_id}")
        print(f"Checked {len(sources):,} edges in {batch.snapshot_id}", flush=True)
        return AccountGraph(batch.dataset_id, batch.snapshot_id, batch.as_of, batch.currency, batch.feature_version,
                            batch.rows, tuple(history), (tuple(sources), tuple(destinations)))

    return load


def load_frozen_inputs(extract_dir, label_dir, input_dir, *, validation_only=False):
    extract_path = extract_dir / "manifest.json"
    plan_path = label_dir / "split-plan.json"
    inputs_path = input_dir / "manifest.json"
    extract, plan, inputs = (json.loads(path.read_bytes()) for path in (extract_path, plan_path, inputs_path))
    hashes = {name: file_info(path)["sha256"] for name, path in (
        ("extract_manifest", extract_path), ("split_plan", plan_path), ("input_manifest", inputs_path)
    )}
    if (inputs["dataset_id"] != DATASET_ID or inputs["dataset_id"] != extract["dataset_id"]
            or inputs["dataset_version"] != extract["dataset_version"] or inputs["currency"] != extract["currency"]
            or inputs["feature_version"] != FEATURE_VERSION or tuple(inputs["feature_names"]) != FEATURE_NAMES
            or inputs["source_extract_sha256"] != hashes["extract_manifest"]
            or inputs["source_split_plan_sha256"] != hashes["split_plan"]
            or plan["source_manifest_sha256"] != hashes["extract_manifest"]):
        raise ValueError("Input, extract, and label manifests do not describe the same benchmark")
    ledger_file = checked_file(extract_dir / "transactions.jsonl", extract["artifacts"]["transactions.jsonl"])
    label_file = checked_file(label_dir / "account-labels.jsonl", plan["artifacts"]["account-labels.jsonl"])
    batches, edge_files, snapshots, excluded = [], {}, {}, set()
    previous_accounts = None
    for source, scheduled in zip(inputs["snapshots"], plan["snapshots"], strict=True):
        snapshot_id = source["snapshot_id"]
        if any(source[key] != scheduled[key] for key in ("snapshot_id", "as_of", "partition")):
            raise ValueError("Frozen snapshot does not match the split plan")
        if validation_only and source["partition"] == "test":
            excluded.add(snapshot_id)
            continue
        feature_file = checked_file(input_dir / snapshot_id / "features.jsonl", source["features"])
        edge_files[snapshot_id] = checked_file(input_dir / snapshot_id / "edges.csv.gz", source["edges"])
        snapshots[snapshot_id] = source
        rows = tuple(AccountFeatureRow(row["account_id"], tuple(row["values"])) for row in read_jsonl(feature_file))
        accounts = tuple(row.account_id for row in rows)
        if len(rows) != source["accounts"] or (previous_accounts is not None and previous_accounts != accounts):
            raise ValueError(f"Frozen account roster differs in {snapshot_id}")
        previous_accounts = accounts
        batches.append(AccountFeatureBatch(DATASET_ID, snapshot_id, source["as_of"], inputs["currency"],
                                           FEATURE_VERSION, rows))

    labels = [AccountLabel(**row) for row in read_jsonl(label_file) if row["snapshot_id"] not in excluded]
    blocks = daily_ledger(ledger_file, set(previous_accounts), inputs["currency"], extract)
    return batches, labels, graph_loader(blocks, edge_files, snapshots), SplitBoundaries(**plan["boundaries"]), inputs, hashes


def run(extract_dir, label_dir, input_dir, output, review_budget, selection=None):
    if output.exists():
        raise FileExistsError(output)
    batches, labels, load_graph, boundaries, inputs, hashes = load_frozen_inputs(extract_dir, label_dir, input_dir)
    config = GraphSAGEConfig()
    model_version = "amlsim-24k-graphsage-v1"
    if selection is not None:
        validation = json.loads(selection.read_bytes())
        if (validation["mode"] != "amlsim_graphsage_validation_only"
                or validation["provenance_sha256"] != hashes):
            raise ValueError("GraphSAGE selection must come from validation on these frozen inputs")
        chosen = validation["selected_graphsage_variant"]
        candidate = validation["graphsage"][chosen]
        if candidate["metrics"]["review_budget"] != review_budget:
            raise ValueError("GraphSAGE selection used a different review budget")
        config = GraphSAGEConfig(**candidate["config"])
        model_version = f"amlsim-24k-graphsage-{chosen}"
        hashes["graphsage_selection"] = file_info(selection)["sha256"]
    report = run_graph_benchmark(
        batches, labels, load_graph, dataset_version=inputs["dataset_version"],
        boundaries=boundaries, review_budget=review_budget,
        lightgbm_version="amlsim-24k-lightgbm-v1", graphsage_version=model_version, graphsage_config=config,
    )
    coverage = asdict(report.coverage)
    if coverage != inputs["split_coverage"]:
        raise ValueError("Benchmark label and feature coverage differs from the frozen inputs")
    payload = {
        "mode": "amlsim_24k_synthetic_benchmark", "provenance_sha256": hashes,
        "runtime": {"python": platform.python_version(), **{name: version(name) for name in (
            "lightgbm", "torch", "torch-geometric", "numpy"
        )}},
        **asdict(report),
    }
    encoded = json.dumps(payload, indent=2, allow_nan=False) + "\n"
    with output.open("x", encoding="utf-8") as handle:
        handle.write(encoded)
    print(json.dumps({"lightgbm": payload["lightgbm"], "graphsage": payload["graphsage"]}))
    print(f"Wrote {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extract_dir", type=external_path)
    parser.add_argument("label_dir", type=external_path)
    parser.add_argument("input_dir", type=external_path)
    parser.add_argument("output", type=external_path)
    parser.add_argument("--review-budget", type=int, default=100, help="Number of test account-snapshot observations")
    parser.add_argument("--graphsage-selection", type=external_path, help="Validation-only selection report")
    args = parser.parse_args()
    run(args.extract_dir, args.label_dir, args.input_dir, args.output, args.review_budget, args.graphsage_selection)


if __name__ == "__main__":
    main()
