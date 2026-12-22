"""Select GraphSAGE on the development simulation and evaluate a fresh simulation."""

import argparse
import json
from dataclasses import asdict, replace

from amlsim_benchmark import load_frozen_inputs
from amlsim_extract import SEED, external_path, file_info
from amlsim_graphsage_validation import diagnose_ranking
from amlsim_selection import selected_graphsage
from stratum_ml.baselines.lightgbm import score_lightgbm, train_lightgbm
from stratum_ml.evaluation.ranking import evaluate_test_ranking
from stratum_ml.training.graphsage import GraphSAGEConfig, score_graphsage, train_graphsage
from stratum_ml.training.split import build_chronological_split


BUDGET = 100
HOLDOUT_SEED = 43


def load_run(root, *, development):
    stem = "amlsim-24k" if development else f"amlsim-24k-seed{HOLDOUT_SEED}"
    extract = root / f"{stem}-v1"
    suffix = "-v1" if development else ""
    manifest = json.loads((extract / "manifest.json").read_bytes())
    if manifest["simulator"]["seed"] != (SEED if development else HOLDOUT_SEED):
        raise ValueError("Unexpected simulator seed for the requested split")
    batches, labels, load_graph, boundaries, _, hashes = load_frozen_inputs(
        extract, root / f"{stem}-labels{suffix}", root / f"{stem}-inputs{suffix}", validation_only=development,
    )
    split = build_chronological_split(batches, labels, boundaries=boundaries)
    return split, batches, load_graph, hashes, manifest["artifacts"]["transactions.jsonl"]["sha256"]


def cohort_batches(batches, partition):
    ids = {example.snapshot_id for example in partition.examples}
    return [batch for batch in batches if batch.snapshot_id in ids]


def write_report(path, report):
    with path.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(f"Wrote {path}")


def tune(root, previous, output):
    split, batches, load_graph, hashes, _ = load_run(root, development=True)
    if split.test.examples:
        raise ValueError("Test observations cannot enter model selection")
    prior = json.loads(previous.read_bytes())
    _, settings = selected_graphsage(prior, hashes, BUDGET)
    baseline = GraphSAGEConfig(**settings)
    train_graphs = [load_graph(batch) for batch in cohort_batches(batches, split.train)]
    valid_graphs = [load_graph(batch) for batch in cohort_batches(batches, split.validation)]
    candidates = {"previous": baseline, **{
        f"distinct_{days}d": replace(baseline, distinct_counterparties=True, message_history_days=days)
        for days in (3, 7, 14)
    }}
    for gamma in (1.0, 2.0):
        candidates[f"focal_{gamma:g}"] = replace(baseline, focal_gamma=gamma)
    results = {}
    for name, config in candidates.items():
        model = train_graphsage(train_graphs, split, model_version=name, config=config)
        scores = [score_graphsage(model, graph) for graph in valid_graphs]
        results[name] = {"config": asdict(config), **diagnose_ranking(split, scores, BUDGET)}
        print(name, results[name]["top_k_true_positives"], results[name]["metrics"]["average_precision"], flush=True)
    winner = max(results, key=lambda name: (results[name]["top_k_true_positives"],
                                           results[name]["metrics"]["average_precision"]))
    write_report(output, {"mode": "amlsim_fresh_holdout_validation", "development_sha256": hashes,
                          "budget": BUDGET, "winner": winner, "results": results})


def evaluate(root, selection, output):
    dev, dev_batches, load_dev, dev_hashes, dev_ledger = load_run(root, development=True)
    record = json.loads(selection.read_bytes())
    if (record["mode"], record["development_sha256"], record["budget"]) != (
        "amlsim_fresh_holdout_validation", dev_hashes, BUDGET,
    ) or dev.test.examples:
        raise ValueError("Expected a locked selection from development validation")
    fresh, fresh_batches, load_fresh, fresh_hashes, fresh_ledger = load_run(root, development=False)
    if fresh_ledger == dev_ledger or fresh.boundaries != dev.boundaries:
        raise ValueError("Expected a different simulation with the same chronological protocol")
    train_graphs = [load_dev(batch) for batch in cohort_batches(dev_batches, dev.train)]
    winner = record["winner"]
    graph_models = {name: train_graphsage(train_graphs, dev, model_version=name,
                                        config=GraphSAGEConfig(**record["results"][name]["config"]))
                    for name in dict.fromkeys(("previous", winner))}
    tabular = train_lightgbm(dev, model_version="lightgbm")
    test_batches = cohort_batches(fresh_batches, fresh.test)
    scores = {name: [] for name in graph_models}
    for batch in test_batches:
        graph = load_fresh(batch)
        for name, model in graph_models.items():
            scores[name].append(score_graphsage(model, graph))
        del graph
    scores["lightgbm"] = [score_lightgbm(tabular, batch) for batch in test_batches]
    metrics = {name: asdict(evaluate_test_ranking(fresh, batches, review_budget=BUDGET))
               for name, batches in scores.items()}
    write_report(output, {"mode": "fresh_amlsim_holdout", "development_seed": SEED, "holdout_seed": HOLDOUT_SEED,
                          "development_sha256": dev_hashes, "holdout_sha256": fresh_hashes,
                          "selection_sha256": file_info(selection)["sha256"], "winner": winner, "metrics": metrics})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("tune", "evaluate"))
    for name in ("root", "selection", "output"):
        parser.add_argument(name, type=external_path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    action = tune if args.stage == "tune" else evaluate
    action(args.root, args.selection, args.output)


if __name__ == "__main__":
    main()
