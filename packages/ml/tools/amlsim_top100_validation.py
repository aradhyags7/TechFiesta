"""Compare seven-day GraphSAGE and rank blends at a fixed validation budget."""

import argparse
import json
from dataclasses import asdict, replace
from itertools import groupby

from amlsim_benchmark import load_frozen_inputs
from amlsim_extract import external_path, file_info
from amlsim_graphsage_validation import diagnose_ranking
from stratum_ml.baselines.lightgbm import LightGBMAccountScore, score_lightgbm, train_lightgbm
from stratum_ml.training.graphsage import GraphSAGEConfig, score_graphsage, train_graphsage
from stratum_ml.training.split import build_chronological_split


BUDGET = 100


def percentile_scores(batches):
    """Map ties to their average rank across all scored observations, without labels."""
    ranked = sorted((row.score, batch.snapshot_id, row.account_id) for batch in batches for row in batch.rows)
    percentiles = {}
    offset = 0
    for _, group in groupby(ranked, key=lambda row: row[0]):
        tied = list(group)
        percentile = (offset + len(tied) / 2) / len(ranked)
        for _, snapshot_id, account_id in tied:
            percentiles[snapshot_id, account_id] = percentile
        offset += len(tied)
    return percentiles


def blend_scores(tabular_batches, graph_batches, weight, model_version):
    tabular = percentile_scores(tabular_batches)
    graph = percentile_scores(graph_batches)
    if tabular.keys() != graph.keys():
        raise ValueError("Ranking blend requires matching score coverage")
    return [replace(batch, model_version=model_version, rows=tuple(
        LightGBMAccountScore(row.account_id, (1 - weight) * tabular[batch.snapshot_id, row.account_id]
                             + weight * graph[batch.snapshot_id, row.account_id])
        for row in batch.rows
    )) for batch in tabular_batches]


def run(extract, label_dir, inputs, selection, output):
    if output.exists():
        raise FileExistsError(output)
    batches, labels, load_graph, boundaries, _, hashes = load_frozen_inputs(
        extract, label_dir, inputs, validation_only=True,
    )
    previous = json.loads(selection.read_bytes())
    if (previous["mode"] != "amlsim_graphsage_validation_only" or previous["provenance_sha256"] != hashes):
        raise ValueError("Expected the earlier validation report for these frozen inputs")
    split = build_chronological_split(batches, labels, boundaries=boundaries)
    if split.test.examples:
        raise ValueError("This experiment only uses training and validation observations")
    train_ids = {example.snapshot_id for example in split.train.supervised_examples}
    validation_ids = {example.snapshot_id for example in split.validation.examples}
    train_graphs = [load_graph(batch) for batch in batches if batch.snapshot_id in train_ids]
    validation_batches = [batch for batch in batches if batch.snapshot_id in validation_ids]
    validation_graphs = [load_graph(batch) for batch in validation_batches]
    tabular = train_lightgbm(split, model_version="amlsim-24k-lightgbm-v1")
    tabular_scores = [score_lightgbm(tabular, batch) for batch in validation_batches]
    results = {"lightgbm": diagnose_ranking(split, tabular_scores, BUDGET)}
    selected_name = previous["selected_graphsage_variant"]
    for kind in (selected_name, "balanced_7d"):
        original = GraphSAGEConfig(**previous["graphsage"][kind]["config"])
        if original.message_history_days != 7:
            raise ValueError("Expected seven-day GraphSAGE configurations")
        for epochs in (original.epochs, 80):
            config = replace(original, epochs=epochs)
            name = f"{kind}_{epochs}epochs"
            model = train_graphsage(train_graphs, split, model_version=name, config=config)
            scores = [score_graphsage(model, graph) for graph in validation_graphs]
            results[name] = {"graphsage_config": asdict(config), **diagnose_ranking(split, scores, BUDGET)}
            for weight in (0.1, 0.25, 0.5):
                blend_name = f"{name}_blend_{weight:g}"
                blended = blend_scores(tabular_scores, scores, weight, blend_name)
                results[blend_name] = {"graphsage_config": asdict(config), "graphsage_rank_weight": weight,
                                       **diagnose_ranking(split, blended, BUDGET)}
            print(f"Scored {name} and its blends on validation", flush=True)

    def order(name):
        result = results[name]
        return result["top_k_true_positives"], result["metrics"]["average_precision"]

    standalone = [name for name, result in results.items()
                  if "graphsage_config" in result and "graphsage_rank_weight" not in result]
    report = {"mode": "amlsim_top100_validation_only", "input_sha256": hashes,
              "previous_validation_sha256": file_info(selection)["sha256"],
              "selection_rule": "most top-100 positives, then highest average precision, then first listed",
              "best_standalone_graphsage": max(standalone, key=order),
              "best_overall": max(results, key=order), "results": results}
    with output.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(f"Wrote {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("extract", "label_dir", "inputs", "selection", "output"):
        parser.add_argument(name, type=external_path)
    args = parser.parse_args()
    run(args.extract, args.label_dir, args.inputs, args.selection, args.output)


if __name__ == "__main__":
    main()
