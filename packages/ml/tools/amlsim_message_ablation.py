"""Controlled message-passing attenuation and gating ablation for DirectedGraphSAGE."""

import argparse
import json
import time
from dataclasses import asdict, replace
from statistics import mean, pstdev

from amlsim_benchmark import load_frozen_inputs
from amlsim_extract import SEED, external_path, file_info
from amlsim_graphsage_validation import diagnose_ranking
from amlsim_residual_experiment import cohort_batches, diagnose_test_ranking, load_run, loss_summary, write_report
from amlsim_selection import selected_graphsage
from stratum_ml.baselines.lightgbm import score_lightgbm, train_lightgbm
from stratum_ml.training.graphsage import (
    GraphSAGEConfig,
    score_graphsage,
    train_feature_only_control,
    train_graphsage,
)
from stratum_ml.training.split import build_chronological_split


BUDGET = 100
INIT_SEEDS = (42, 123, 2026)
HOLDOUT_SEED = 45
PRIMARY_INIT_SEED = 42
ELIGIBLE = ("previous", "attenuated_025", "gated_010")


def aggregate_runs(runs):
    hits = [r["top_k_true_positives"] for r in runs]
    aps = [r["metrics"]["average_precision"] for r in runs]
    p100 = [r["metrics"]["precision_at_k"] for r in runs]
    r100 = [r["metrics"]["recall_at_k"] for r in runs]
    ranks = [r["first_positive_rank"] for r in runs]
    return {
        "seeds": [r["init_seed"] for r in runs],
        "mean_top_k_true_positives": mean(hits),
        "std_top_k_true_positives": pstdev(hits),
        "mean_precision_at_k": mean(p100),
        "mean_recall_at_k": mean(r100),
        "mean_average_precision": mean(aps),
        "std_average_precision": pstdev(aps),
        "mean_first_positive_rank": mean(ranks),
        "std_first_positive_rank": pstdev(ranks),
        "mean_runtime_seconds": round(mean(r["runtime_seconds"] for r in runs), 3),
    }


def extract_gate_info(network):
    info = {"effective_gates": network.gate_values(), "gate_gradients": {}}
    for layer_name in ("hidden", "encoder"):
        layer = getattr(network, layer_name)
        grads = {}
        for attr, direction in (("incoming_gate_logit", "incoming"), ("outgoing_gate_logit", "outgoing")):
            param = getattr(layer, attr)
            if param is not None and param.grad is not None:
                grads[direction] = float(param.grad.item())
        if grads:
            info["gate_gradients"][layer_name] = grads
    return info


def tune(root, previous, output):
    split, batches, load_graph, hashes, _ = load_run(root, development=True)
    if split.test.examples:
        raise ValueError("Test observations cannot enter model selection")
    prior = json.loads(previous.read_bytes())
    _, settings = selected_graphsage(prior, hashes, BUDGET)
    baseline = replace(
        GraphSAGEConfig(**settings),
        residual_self_head=False,
        message_scale=1.0,
        learnable_message_gates=False,
    )
    train_graphs = [load_graph(batch) for batch in cohort_batches(batches, split.train)]
    valid_batches = cohort_batches(batches, split.validation)
    valid_graphs = [load_graph(batch) for batch in valid_batches]

    # Reference LightGBM baseline (deterministic single run).
    t0 = time.perf_counter()
    tabular = train_lightgbm(split, model_version="lightgbm")
    tabular_scores = [score_lightgbm(tabular, batch) for batch in valid_batches]
    lightgbm_result = {
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        **diagnose_ranking(split, tabular_scores, BUDGET),
    }
    print(
        f"lightgbm: hits={lightgbm_result['top_k_true_positives']} "
        f"ap={lightgbm_result['metrics']['average_precision']:.6f} "
        f"first_rank={lightgbm_result['first_positive_rank']} "
        f"time={lightgbm_result['runtime_seconds']}s",
        flush=True,
    )

    specs = {
        "previous": ("eligible", replace(baseline, message_scale=1.0, learnable_message_gates=False)),
        "attenuated_025": ("eligible", replace(baseline, message_scale=0.25, learnable_message_gates=False)),
        "gated_010": ("eligible", replace(baseline, message_scale=1.0, learnable_message_gates=True)),
        "zero_message": ("diagnostic_only", replace(baseline, message_scale=0.0, learnable_message_gates=False)),
        "feature_only": ("diagnostic_only", baseline),
    }

    results = {}
    diagnostics = {"lightgbm": lightgbm_result}
    for name, (role, base_cfg) in specs.items():
        runs = []
        for init_seed in INIT_SEEDS:
            cfg = replace(base_cfg, seed=init_seed)
            t0 = time.perf_counter()
            if name == "feature_only":
                model = train_feature_only_control(train_graphs, split, model_version=f"{name}_s{init_seed}", config=cfg)
            else:
                model = train_graphsage(train_graphs, split, model_version=f"{name}_s{init_seed}", config=cfg)
            scores = [score_graphsage(model, graph) for graph in valid_graphs]
            elapsed = round(time.perf_counter() - t0, 3)
            run_entry = {
                "init_seed": init_seed,
                "config": asdict(cfg),
                "runtime_seconds": elapsed,
                "training_loss_summary": loss_summary(model.training_loss),
                **diagnose_ranking(split, scores, BUDGET),
            }
            if name != "feature_only":
                run_entry["gates"] = extract_gate_info(model.network)
            runs.append(run_entry)
            print(
                f"{name}[seed={init_seed}]: hits={run_entry['top_k_true_positives']} "
                f"ap={run_entry['metrics']['average_precision']:.6f} "
                f"first_rank={run_entry['first_positive_rank']} time={elapsed}s",
                flush=True,
            )
        summary = {"role": role, "aggregate": aggregate_runs(runs), "runs": runs}
        if role == "eligible":
            results[name] = summary
        else:
            diagnostics[name] = summary
        agg = summary["aggregate"]
        print(
            f"  => {name} MEAN: hits={agg['mean_top_k_true_positives']:.3f} "
            f"ap={agg['mean_average_precision']:.6f} "
            f"first_rank={agg['mean_first_positive_rank']:.2f}",
            flush=True,
        )

    winner = max(
        ELIGIBLE,
        key=lambda name: (
            results[name]["aggregate"]["mean_top_k_true_positives"],
            results[name]["aggregate"]["mean_average_precision"],
            -results[name]["aggregate"]["mean_first_positive_rank"],
        ),
    )
    print(f"WINNER: {winner}", flush=True)

    write_report(output, {
        "mode": "amlsim_message_ablation_validation_only",
        "development_seed": SEED,
        "init_seeds": list(INIT_SEEDS),
        "primary_init_seed": PRIMARY_INIT_SEED,
        "development_sha256": hashes,
        "previous_selection_sha256": file_info(previous)["sha256"],
        "budget": BUDGET,
        "selection_rule": "mean top-100 hits, then mean AP, then lower mean first positive rank, then previous on exact tie",
        "winner": winner,
        "results": results,
        "diagnostic_controls": diagnostics,
    })


def evaluate(root, selection, output, *, holdout_seed=HOLDOUT_SEED):
    dev, dev_batches, load_dev, dev_hashes, dev_ledger = load_run(root, development=True)
    record = json.loads(selection.read_bytes())
    if (
        record["mode"] != "amlsim_message_ablation_validation_only"
        or record["development_sha256"] != dev_hashes
        or record["budget"] != BUDGET
        or record["winner"] not in ELIGIBLE
        or dev.test.examples
    ):
        raise ValueError("Expected a locked message-ablation validation selection for these frozen inputs")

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
        base_dict = dict(record["results"][name]["runs"][0]["config"])
        base_dict["seed"] = PRIMARY_INIT_SEED
        config = GraphSAGEConfig(**base_dict)
        t0 = time.perf_counter()
        model = train_graphsage(train_graphs, dev, model_version=name, config=config)
        scores = [score_graphsage(model, graph) for graph in test_graphs]
        results[name] = {
            "config": asdict(config),
            "runtime_seconds": round(time.perf_counter() - t0, 3),
            "training_loss_summary": loss_summary(model.training_loss),
            "gates": extract_gate_info(model.network),
            **diagnose_test_ranking(fresh, scores, BUDGET),
        }

    write_report(output, {
        "mode": "fresh_amlsim_holdout_message_ablation",
        "development_seed": SEED,
        "holdout_seed": holdout_seed,
        "primary_init_seed": PRIMARY_INIT_SEED,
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
