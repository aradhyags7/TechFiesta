"""Controlled training-only per-channel input standardization experiment on AMLSim."""

import argparse
from dataclasses import asdict, replace
import json
from statistics import mean, pstdev
import time

import numpy as np

from amlsim_extract import SEED, external_path, file_info
from amlsim_graphsage_validation import diagnose_ranking
from amlsim_message_ablation import aggregate_runs
from amlsim_residual_experiment import cohort_batches, diagnose_test_ranking, load_run, loss_summary, write_report
from amlsim_selection import selected_graphsage
from stratum_ml.baselines.lightgbm import score_lightgbm, train_lightgbm
from stratum_ml.features import FEATURE_NAMES
from stratum_ml.training.graphsage import (
    GraphSAGEConfig,
    InputStandardizer,
    _graph_tensors,
    score_graphsage,
    train_feature_only_control,
    train_graphsage,
)


BUDGET = 100
INIT_SEEDS = (42, 123, 2026)
PRIMARY_INIT_SEED = 42
HOLDOUT_SEED = 46
ELIGIBLE = ("previous", "std_previous", "std_attenuated_025")


def _spearman(xs, ys):
    x = np.asarray(xs, dtype=np.float64)
    y = np.asarray(ys, dtype=np.float64)
    if len(x) < 2 or np.std(x) == 0.0 or np.std(y) == 0.0:
        return 0.0

    def _ranks(a):
        order = np.argsort(a, kind="mergesort")
        sa = a[order]
        out = np.empty(len(a), dtype=np.float64)
        i = 0
        while i < len(a):
            j = i
            while j + 1 < len(a) and sa[j + 1] == sa[i]:
                j += 1
            out[order[i : j + 1]] = 0.5 * (i + j) + 1.0
            i = j + 1
        return out

    return float(np.corrcoef(_ranks(x), _ranks(y))[0, 1])


def _degree_and_fp_stats(graphs, cfg_7d, score_batches, targets_map, budget=BUDGET):
    feat_idx = {name: i for i, name in enumerate(FEATURE_NAMES)}
    node_deg = {}
    node_in_amt = {}
    for g in graphs:
        _, fwd, _ = _graph_tensors(g, cfg_7d)
        n = len(g.account_rows)
        in_deg = np.bincount(fwd[1].numpy(), minlength=n)
        out_deg = np.bincount(fwd[0].numpy(), minlength=n)
        tot_deg = in_deg + out_deg
        for i, row in enumerate(g.account_rows):
            node_deg[(g.snapshot_id, row.account_id)] = int(tot_deg[i])
            node_in_amt[(g.snapshot_id, row.account_id)] = int(row.values[feat_idx["in_amount_minor_7d"]])

    ranked = sorted(
        (-row.score, batch.snapshot_id, row.account_id, targets_map[(batch.snapshot_id, row.account_id)])
        for batch in score_batches
        for row in batch.rows
        if (batch.snapshot_id, row.account_id) in targets_map
    )
    scores_all = [-r[0] for r in ranked]
    degs_all = [node_deg[(r[1], r[2])] for r in ranked]
    fp_keys = [(r[1], r[2]) for r in ranked[:budget] if r[3] == 0]
    fp_degs = [node_deg[k] for k in fp_keys]
    fp_amts = [node_in_amt[k] for k in fp_keys]
    return {
        "spearman_score_vs_tot_deg_7d": round(_spearman(scores_all, degs_all), 4),
        "top100_fp_count": len(fp_keys),
        "top100_fp_tot_deg_7d_median": round(float(np.median(fp_degs)), 2) if fp_degs else None,
        "top100_fp_tot_deg_7d_mean": round(float(np.mean(fp_degs)), 2) if fp_degs else None,
        "top100_fp_in_amount_minor_7d_median": round(float(np.median(fp_amts)), 2) if fp_amts else None,
    }


def _validation_bce_loss(model, valid_graphs, split):
    """Compute weighted BCE validation loss using exact training class weight (diagnostic only)."""
    import torch
    from torch.nn.functional import binary_cross_entropy_with_logits

    targets_by_snap = {}
    for ex in split.validation.supervised_examples:
        targets_by_snap.setdefault(ex.snapshot_id, []).append(ex)
    positives = sum(ex.target for ex in split.validation.supervised_examples)
    negatives = len(split.validation.supervised_examples) - positives
    w = model.config.positive_class_weight
    pos_w = torch.tensor(w, dtype=torch.float32) if w != 1.0 else None
    total_w = negatives + positives * w
    total_loss = 0.0
    model.network.eval()
    with torch.no_grad():
        for g in valid_graphs:
            exs = targets_by_snap.get(g.snapshot_id, ())
            if not exs:
                continue
            idx_map = {r.account_id: i for i, r in enumerate(g.account_rows)}
            node_idx = torch.tensor([idx_map[ex.features.account_id] for ex in exs], dtype=torch.long)
            y = torch.tensor([ex.target for ex in exs], dtype=torch.float32)
            logits, _ = model.network(*_graph_tensors(g, model.config, model.input_standardizer))
            total_loss += float(
                binary_cross_entropy_with_logits(logits[node_idx], y, pos_weight=pos_w, reduction="sum").item()
            )
    return round(total_loss / total_w, 6)


def tune(root, previous, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    output = out_dir / "amlsim-24k-standardization-validation.json"
    if output.exists():
        raise FileExistsError(output)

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
        standardize_inputs=False,
    )
    train_graphs = [load_graph(b) for b in cohort_batches(batches, split.train)]
    val_batches = cohort_batches(batches, split.validation)
    val_graphs = [load_graph(b) for b in val_batches]
    val_targets = {(ex.snapshot_id, ex.features.account_id): ex.target for ex in split.validation.supervised_examples}

    t0 = time.perf_counter()
    lgb_model = train_lightgbm(split, model_version="lightgbm")
    lgb_scores = [score_lightgbm(lgb_model, b) for b in val_batches]
    lgb_res = {
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        **diagnose_ranking(split, lgb_scores, BUDGET),
        **_degree_and_fp_stats(val_graphs, baseline, lgb_scores, val_targets, BUDGET),
    }
    print(
        f"lightgbm: hits={lgb_res['top_k_true_positives']} "
        f"ap={lgb_res['metrics']['average_precision']:.6f} "
        f"1st={lgb_res['first_positive_rank']} "
        f"fp_deg_med={lgb_res['top100_fp_tot_deg_7d_median']} "
        f"deg_corr={lgb_res['spearman_score_vs_tot_deg_7d']}",
        flush=True,
    )

    specs = {
        "previous": ("eligible", replace(baseline, standardize_inputs=False, message_scale=1.0)),
        "std_previous": ("eligible", replace(baseline, standardize_inputs=True, message_scale=1.0)),
        "std_attenuated_025": ("eligible", replace(baseline, standardize_inputs=True, message_scale=0.25)),
        "std_feature_only": ("diagnostic_only", replace(baseline, standardize_inputs=True, message_scale=1.0)),
    }

    results = {}
    diagnostics = {"lightgbm": lgb_res}
    fitted_standardizer_record = None

    for name, (role, base_cfg) in specs.items():
        runs = []
        for init_seed in INIT_SEEDS:
            cfg = replace(base_cfg, seed=init_seed)
            t0 = time.perf_counter()
            if name == "std_feature_only":
                model = train_feature_only_control(train_graphs, split, model_version=f"{name}_s{init_seed}", config=cfg)
            else:
                model = train_graphsage(train_graphs, split, model_version=f"{name}_s{init_seed}", config=cfg)
            scores = [score_graphsage(model, g) for g in val_graphs]
            elapsed = round(time.perf_counter() - t0, 3)
            val_loss = _validation_bce_loss(model, val_graphs, split)
            fp_stats = _degree_and_fp_stats(val_graphs, baseline, scores, val_targets, BUDGET)
            std_hash = model.input_standardizer.sha256() if model.input_standardizer is not None else None
            if model.input_standardizer is not None:
                rec = {"sha256": std_hash, **model.input_standardizer.to_dict()}
                if fitted_standardizer_record is None:
                    fitted_standardizer_record = rec
                else:
                    assert fitted_standardizer_record["sha256"] == std_hash, "Training standardizer hash mismatch!"
            run_entry = {
                "init_seed": init_seed,
                "config": asdict(cfg),
                "runtime_seconds": elapsed,
                "training_loss_summary": loss_summary(model.training_loss),
                "validation_weighted_bce_loss": val_loss,
                "standardizer_sha256": std_hash,
                **diagnose_ranking(split, scores, BUDGET),
                **fp_stats,
            }
            runs.append(run_entry)
            print(
                f"{name}[seed={init_seed}]: hits={run_entry['top_k_true_positives']} "
                f"ap={run_entry['metrics']['average_precision']:.6f} "
                f"1st={run_entry['first_positive_rank']} "
                f"fp_deg_med={run_entry['top100_fp_tot_deg_7d_median']} "
                f"deg_corr={run_entry['spearman_score_vs_tot_deg_7d']} "
                f"val_loss={val_loss} time={elapsed}s",
                flush=True,
            )
        summary = {"role": role, "aggregate": aggregate_runs(runs), "runs": runs}
        agg = summary["aggregate"]
        agg["mean_fp_tot_deg_7d_median"] = round(mean(r["top100_fp_tot_deg_7d_median"] for r in runs), 2)
        agg["mean_spearman_score_vs_tot_deg_7d"] = round(mean(r["spearman_score_vs_tot_deg_7d"] for r in runs), 4)
        agg["mean_validation_weighted_bce_loss"] = round(mean(r["validation_weighted_bce_loss"] for r in runs), 6)
        if role == "eligible":
            results[name] = summary
        else:
            diagnostics[name] = summary
        print(
            f"  => {name} MEAN: hits={agg['mean_top_k_true_positives']:.3f} "
            f"ap={agg['mean_average_precision']:.6f} "
            f"1st={agg['mean_first_positive_rank']:.2f} "
            f"fp_deg_med={agg['mean_fp_tot_deg_7d_median']:.1f} "
            f"deg_corr={agg['mean_spearman_score_vs_tot_deg_7d']:.4f}",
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

    std_path = out_dir / "input-standardizer-seed42.json"
    std_path.write_text(json.dumps(fitted_standardizer_record, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    write_report(output, {
        "mode": "amlsim_standardization_validation_only",
        "development_seed": SEED,
        "init_seeds": list(INIT_SEEDS),
        "primary_init_seed": PRIMARY_INIT_SEED,
        "development_sha256": hashes,
        "previous_selection_sha256": file_info(previous)["sha256"],
        "standardizer_artifact": str(std_path),
        "standardizer_sha256": fitted_standardizer_record["sha256"],
        "standardizer": fitted_standardizer_record,
        "budget": BUDGET,
        "selection_rule": "mean top-100 hits, then mean AP, then lower mean first positive rank, then previous on exact tie",
        "winner": winner,
        "results": results,
        "diagnostic_controls": diagnostics,
    })


def evaluate(root, selection, output, *, holdout_seed=HOLDOUT_SEED):
    if output.exists():
        raise FileExistsError(output)
    dev, dev_batches, load_dev, dev_hashes, dev_ledger = load_run(root, development=True)
    record = json.loads(selection.read_bytes())
    if (
        record["mode"] != "amlsim_standardization_validation_only"
        or record["development_sha256"] != dev_hashes
        or record["budget"] != BUDGET
        or record["winner"] not in ELIGIBLE
        or dev.test.examples
    ):
        raise ValueError("Expected a locked standardization validation selection for these frozen inputs")

    fresh, fresh_batches, load_fresh, fresh_hashes, fresh_ledger = load_run(
        root, development=False, holdout_seed=holdout_seed,
    )
    if fresh_ledger == dev_ledger or fresh.boundaries != dev.boundaries:
        raise ValueError("Expected a different simulation with the same chronological protocol")

    train_graphs = [load_dev(b) for b in cohort_batches(dev_batches, dev.train)]
    test_batches = cohort_batches(fresh_batches, fresh.test)
    test_graphs = [load_fresh(b) for b in test_batches]
    test_targets = {(ex.snapshot_id, ex.features.account_id): ex.target for ex in fresh.test.supervised_examples}

    winner = record["winner"]
    eval_names = list(dict.fromkeys(("previous", winner)))

    results = {}
    base_cfg_for_stats = GraphSAGEConfig(**record["results"]["previous"]["runs"][0]["config"])
    t0 = time.perf_counter()
    lgb_model = train_lightgbm(dev, model_version="lightgbm")
    lgb_scores = [score_lightgbm(lgb_model, b) for b in test_batches]
    results["lightgbm"] = {
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        **diagnose_test_ranking(fresh, lgb_scores, BUDGET),
        **_degree_and_fp_stats(test_graphs, base_cfg_for_stats, lgb_scores, test_targets, BUDGET),
    }

    for name in eval_names:
        cfg_dict = dict(record["results"][name]["runs"][0]["config"])
        cfg_dict["seed"] = PRIMARY_INIT_SEED
        cfg = GraphSAGEConfig(**cfg_dict)
        t0 = time.perf_counter()
        model = train_graphsage(train_graphs, dev, model_version=name, config=cfg)
        if cfg.standardize_inputs:
            assert model.input_standardizer is not None
            assert model.input_standardizer.sha256() == record["standardizer_sha256"], (
                "Holdout standardizer SHA-256 does not match locked validation standardizer!"
            )
        scores = [score_graphsage(model, g) for g in test_graphs]
        results[name] = {
            "config": asdict(cfg),
            "runtime_seconds": round(time.perf_counter() - t0, 3),
            "training_loss_summary": loss_summary(model.training_loss),
            "standardizer_sha256": model.input_standardizer.sha256() if model.input_standardizer else None,
            **diagnose_test_ranking(fresh, scores, BUDGET),
            **_degree_and_fp_stats(test_graphs, base_cfg_for_stats, scores, test_targets, BUDGET),
        }

    write_report(output, {
        "mode": "fresh_amlsim_holdout_standardization",
        "development_seed": SEED,
        "holdout_seed": holdout_seed,
        "primary_init_seed": PRIMARY_INIT_SEED,
        "development_sha256": dev_hashes,
        "holdout_sha256": fresh_hashes,
        "selection_sha256": file_info(selection)["sha256"],
        "standardizer_sha256": record["standardizer_sha256"],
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
    if args.stage == "tune":
        tune(args.root, args.selection, args.output)
    else:
        evaluate(args.root, args.selection, args.output, holdout_seed=args.holdout_seed)


if __name__ == "__main__":
    main()
