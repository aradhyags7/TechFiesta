"""Diagnose rare-positive GraphSAGE ranking and select weights on validation only."""

import argparse
import json
import platform
from dataclasses import asdict, replace
from importlib.metadata import version
from math import log, log1p, sqrt
from statistics import median

from amlsim_benchmark import load_frozen_inputs
from amlsim_extract import external_path
from stratum_ml.baselines.lightgbm import score_lightgbm, train_lightgbm
from stratum_ml.evaluation.ranking import evaluate_validation_ranking
from stratum_ml.training.graphsage import GraphSAGEConfig, score_graphsage, train_graphsage
from stratum_ml.training.split import build_chronological_split


def diagnose_ranking(split, scores, review_budget):
    metrics = evaluate_validation_ranking(split, scores, review_budget=review_budget)
    targets = {(row.snapshot_id, row.features.account_id): row.target for row in split.validation.supervised_examples}
    ranked = sorted(
        (-row.score, batch.snapshot_id, row.account_id, targets[batch.snapshot_id, row.account_id])
        for batch in scores for row in batch.rows if (batch.snapshot_id, row.account_id) in targets
    )
    if not 0 < metrics.positive_count < metrics.eligible_count:
        raise ValueError("Ranking diagnostics require confirmed validation positives and negatives")
    first_hit = next(index for index, entry in enumerate(ranked, start=1) if entry[3] == 1)
    positive = [-entry[0] for entry in ranked if entry[3] == 1]
    negative = [-entry[0] for entry in ranked if entry[3] == 0]
    reviewed = ranked[:review_budget]
    return {
        "metrics": asdict(metrics), "first_positive_rank": first_hit,
        "top_k_true_positives": sum(entry[3] for entry in reviewed),
        "review_cutoff_score": -reviewed[-1][0],
        "positive_median_score": median(positive), "positive_max_score": max(positive),
        "negative_median_score": median(negative), "negative_max_score": max(negative),
    }


def run(extract, label_dir, inputs, output, review_budget):
    if output.exists():
        raise FileExistsError(output)
    if review_budget < 1:
        raise ValueError("Review budget must be positive")
    batches, labels, load_graph, boundaries, _, hashes = load_frozen_inputs(
        extract, label_dir, inputs, validation_only=True,
    )
    split = build_chronological_split(batches, labels, boundaries=boundaries)
    if split.test.examples:
        raise ValueError("Test snapshots are out of scope for validation tuning")
    train_ids = set(example.snapshot_id for example in split.train.supervised_examples)
    validation_ids = set(example.snapshot_id for example in split.validation.examples)
    train_graphs = [load_graph(batch) for batch in batches if batch.snapshot_id in train_ids]
    validation_batches = [batch for batch in batches if batch.snapshot_id in validation_ids]
    validation_graphs = [load_graph(batch) for batch in validation_batches]

    training_examples = split.train.supervised_examples
    train_positives = sum(example.target for example in training_examples)
    train_negatives = len(training_examples) - train_positives
    if not train_positives or not train_negatives:
        raise ValueError("Class weighting requires confirmed training positives and negatives")
    prevalence = train_positives / (train_positives + train_negatives)
    ratio = train_negatives / train_positives
    lightgbm = train_lightgbm(split, model_version="amlsim-24k-lightgbm-v1")
    tabular = diagnose_ranking(split, [score_lightgbm(lightgbm, batch) for batch in validation_batches], review_budget)
    results = {}
    candidates = {"unweighted": (1.0, None), "moderate": (sqrt(ratio), None), "balanced": (ratio, None)}
    for days in (7, 14, 28):
        candidates[f"moderate_{days}d"] = sqrt(ratio), days
        candidates[f"balanced_{days}d"] = ratio, days
    for name, (weight, days) in candidates.items():
        config = replace(GraphSAGEConfig(), positive_class_weight=weight, message_history_days=days)
        print(f"Fitting {name} GraphSAGE with training positive weight {weight:.3f}", flush=True)
        model = train_graphsage(train_graphs, split, model_version=f"amlsim-24k-graphsage-{name}", config=config)
        scores = [score_graphsage(model, graph) for graph in validation_graphs]
        statistics = diagnose_ranking(split, scores, review_budget)
        results[name] = {"config": asdict(config), "training_loss": model.training_loss, **statistics}
        print(json.dumps({"variant": name, **statistics}), flush=True)

    selected = max(results, key=lambda name: (results[name]["metrics"]["average_precision"],
                                              results[name]["metrics"]["precision_at_k"]))
    report = {
        "mode": "amlsim_graphsage_validation_only", "provenance_sha256": hashes,
        "runtime": {"python": platform.python_version(), **{name: version(name) for name in (
            "lightgbm", "torch", "torch-geometric", "numpy"
        )}},
        "training_positives": train_positives, "training_negatives": train_negatives,
        "training_positive_prevalence": prevalence,
        "constant_prevalence_unweighted_bce": -prevalence * log(prevalence) - (1 - prevalence) * log1p(-prevalence),
        "selection": "maximum validation average precision, then precision at review budget, then first listed config",
        "selected_graphsage_variant": selected, "lightgbm": tabular, "graphsage": results,
    }
    with output.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(f"Selected {selected}. Wrote {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extract_dir", type=external_path)
    parser.add_argument("label_dir", type=external_path)
    parser.add_argument("input_dir", type=external_path)
    parser.add_argument("output", type=external_path)
    parser.add_argument("--review-budget", type=int, default=100)
    args = parser.parse_args()
    run(args.extract_dir, args.label_dir, args.input_dir, args.output, args.review_budget)


if __name__ == "__main__":
    main()
