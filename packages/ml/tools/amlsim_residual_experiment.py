"""Evaluate residual GraphSAGE and a feature-only diagnostic control on AMLSim."""

import argparse
import json
import time
from dataclasses import asdict, replace

from amlsim_benchmark import load_frozen_inputs
from amlsim_extract import SEED, external_path, file_info
from amlsim_graphsage_validation import diagnose_ranking
from amlsim_selection import selected_graphsage
from stratum_ml.baselines.lightgbm import score_lightgbm, train_lightgbm
from stratum_ml.evaluation.ranking import evaluate_test_ranking
from stratum_ml.training.graphsage import (
    GraphSAGEConfig,
    score_graphsage,
    train_feature_only_control,
    train_graphsage,
)
from stratum_ml.training.split import build_chronological_split


BUDGET = 100
HOLDOUT_SEED = 44


def load_run(root, *, development, holdout_seed=HOLDOUT_SEED):
    stem = "amlsim-24k" if development else f"amlsim-24k-seed{holdout_seed}"
    extract = root / f"{stem}-v1"
    suffix = "-v1" if development else ""
    manifest = json.loads((extract / "manifest.json").read_bytes())
    expected_seed = SEED if development else holdout_seed
    if manifest["simulator"]["seed"] != expected_seed:
        raise ValueError(f"Unexpected simulator seed: expected {expected_seed}, got {manifest['simulator']['seed']}")
    batches, labels, load_graph, boundaries, _, hashes = load_frozen_inputs(
        extract, root / f"{stem}-labels{suffix}", root / f"{stem}-inputs{suffix}", validation_only=development,
    )
    split = build_chronological_split(batches, labels, boundaries=boundaries)
    return split, batches, load_graph, hashes, manifest["artifacts"]["transactions.jsonl"]["sha256"]


def cohort_batches(batches, partition):
    ids = {example.snapshot_id for example in partition.examples}
    return [batch for batch in batches if batch.snapshot_id in ids]


def loss_summary(losses):
    return {
        "epochs_recorded": len(losses),
        "initial": losses[0],
        "min": min(losses),
        "final": losses[-1],
    }


def diagnose_test_ranking(split, scores, review_budget):
    metrics = evaluate_test_ranking(split, scores, review_budget=review_budget)
    targets = {(row.snapshot_id, row.features.account_id): row.target for row in split.test.supervised_examples}
    ranked = sorted(
        (-row.score, batch.snapshot_id, row.account_id, targets[batch.snapshot_id, row.account_id])
        for batch in scores for row in batch.rows if (batch.snapshot_id, row.account_id) in targets
    )
    if not 0 < metrics.positive_count < metrics.eligible_count:
        raise ValueError("Ranking diagnostics require confirmed test positives and negatives")
    first_hit = next(index for index, entry in enumerate(ranked, start=1) if entry[3] == 1)
    reviewed = ranked[:review_budget]
    return {
        "metrics": asdict(metrics),
        "first_positive_rank": first_hit,
        "top_k_true_positives": sum(entry[3] for entry in reviewed),
        "review_cutoff_score": -reviewed[-1][0],
    }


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
    if baseline.residual_self_head:
        raise ValueError("Expected baseline GraphSAGE without residual_self_head")
    residual_config = replace(baseline, residual_self_head=True)

    train_graphs = [load_graph(batch) for batch in cohort_batches(batches, split.train)]
    valid_batches = cohort_batches(batches, split.validation)
    valid_graphs = [load_graph(batch) for batch in valid_batches]

    controls = {}
    t0 = time.perf_counter()
    tabular = train_lightgbm(split, model_version="lightgbm")
    tabular_scores = [score_lightgbm(tabular, batch) for batch in valid_batches]
    controls["lightgbm"] = {
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        **diagnose_ranking(split, tabular_scores, BUDGET),
    }
    print(
        "lightgbm",
        controls["lightgbm"]["top_k_true_positives"],
        controls["lightgbm"]["metrics"]["average_precision"],
        controls["lightgbm"]["first_positive_rank"],
        f"{controls['lightgbm']['runtime_seconds']}s",
        flush=True,
    )

    t0 = time.perf_counter()
    mlp_model = train_feature_only_control(train_graphs, split, model_version="feature_only", config=baseline)
    mlp_scores = [score_graphsage(mlp_model, graph) for graph in valid_graphs]
    controls["feature_only"] = {
        "role": "diagnostic_control_not_selectable",
        "config": asdict(baseline),
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        "training_loss_summary": loss_summary(mlp_model.training_loss),
        **diagnose_ranking(split, mlp_scores, BUDGET),
    }
    print(
        "feature_only",
        controls["feature_only"]["top_k_true_positives"],
        controls["feature_only"]["metrics"]["average_precision"],
        controls["feature_only"]["first_positive_rank"],
        f"{controls['feature_only']['runtime_seconds']}s",
        flush=True,
    )

    candidates = {}
    for name, config in (("previous", baseline), ("residual", residual_config)):
        t0 = time.perf_counter()
        model = train_graphsage(train_graphs, split, model_version=name, config=config)
        scores = [score_graphsage(model, graph) for graph in valid_graphs]
        candidates[name] = {
            "config": asdict(config),
            "runtime_seconds": round(time.perf_counter() - t0, 3),
            "training_loss_summary": loss_summary(model.training_loss),
            **diagnose_ranking(split, scores, BUDGET),
        }
        print(
            name,
            candidates[name]["top_k_true_positives"],
            candidates[name]["metrics"]["average_precision"],
            candidates[name]["first_positive_rank"],
            f"{candidates[name]['runtime_seconds']}s",
            flush=True,
        )

    winner = max(
        ("previous", "residual"),
        key=lambda name: (
            candidates[name]["top_k_true_positives"],
            candidates[name]["metrics"]["average_precision"],
            -candidates[name]["first_positive_rank"],
        ),
    )
    write_report(output, {
        "mode": "amlsim_residual_validation_only",
        "development_seed": SEED,
        "development_sha256": hashes,
        "previous_selection_sha256": file_info(previous)["sha256"],
        "budget": BUDGET,
        "selection_rule": "top-100 hits, then AP, then lowest first positive rank, then previous on exact tie",
        "winner": winner,
        "results": candidates,
        "diagnostic_controls": controls,
    })


def evaluate(root, selection, output, *, holdout_seed=HOLDOUT_SEED):
    dev, dev_batches, load_dev, dev_hashes, dev_ledger = load_run(root, development=True)
    record = json.loads(selection.read_bytes())
    if (
        record["mode"] != "amlsim_residual_validation_only"
        or record["development_sha256"] != dev_hashes
        or record["budget"] != BUDGET
        or record["winner"] not in {"previous", "residual"}
        or dev.test.examples
    ):
        raise ValueError("Expected a locked residual validation selection for these frozen inputs")

    fresh, fresh_batches, load_fresh, fresh_hashes, fresh_ledger = load_run(
        root, development=False, holdout_seed=holdout_seed,
    )
    if fresh_ledger == dev_ledger or fresh.boundaries != dev.boundaries:
        raise ValueError("Expected a different simulation with the same chronological protocol")

    train_graphs = [load_dev(batch) for batch in cohort_batches(dev_batches, dev.train)]
    winner = record["winner"]
    eval_names = list(dict.fromkeys(("previous", winner)))

    test_batches = cohort_batches(fresh_batches, fresh.test)
    test_graphs = [load_fresh(batch) for batch in test_batches]

    results = {}
    t0 = time.perf_counter()
    tabular = train_lightgbm(dev, model_version="lightgbm")
    tabular_scores = [score_lightgbm(tabular, batch) for batch in test_batches]
    results["lightgbm"] = {
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        **diagnose_test_ranking(fresh, tabular_scores, BUDGET),
    }

    for name in eval_names:
        config = GraphSAGEConfig(**record["results"][name]["config"])
        t0 = time.perf_counter()
        model = train_graphsage(train_graphs, dev, model_version=name, config=config)
        scores = [score_graphsage(model, graph) for graph in test_graphs]
        results[name] = {
            "config": asdict(config),
            "runtime_seconds": round(time.perf_counter() - t0, 3),
            "training_loss_summary": loss_summary(model.training_loss),
            **diagnose_test_ranking(fresh, scores, BUDGET),
        }

    write_report(output, {
        "mode": "fresh_amlsim_holdout_residual",
        "development_seed": SEED,
        "holdout_seed": holdout_seed,
        "development_sha256": dev_hashes,
        "holdout_sha256": fresh_hashes,
        "selection_sha256": file_info(selection)["sha256"],
        "budget": BUDGET,
        "winner": winner,
        "results": results,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("tune", "evaluate"))
    for name in ("root", "selection", "output"):
        parser.add_argument(name, type=external_path)
    parser.add_argument("--holdout-seed", type=int, default=HOLDOUT_SEED)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    if args.stage == "tune":
        tune(args.root, args.selection, args.output)
    else:
        evaluate(args.root, args.selection, args.output, holdout_seed=args.holdout_seed)


if __name__ == "__main__":
    main()
