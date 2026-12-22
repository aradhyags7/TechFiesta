"""Compare the baseline and validation-selected AMLSim test reports."""

import argparse
import json

from amlsim_extract import external_path, file_info


def compare(baseline, selected, validation, validation_sha256):
    if any(report["mode"] != "amlsim_24k_synthetic_benchmark" for report in (baseline, selected)):
        raise ValueError("Expected two AMLSim test benchmark reports")
    if validation["mode"] != "amlsim_graphsage_validation_only":
        raise ValueError("Expected a validation-only selection report")
    hashes = baseline["provenance_sha256"]
    if (hashes != validation["provenance_sha256"]
            or selected["provenance_sha256"] != {**hashes, "graphsage_selection": validation_sha256}):
        raise ValueError("Reports do not share the frozen inputs and validation selection")
    if any(baseline[key] != selected[key] for key in ("runtime", "coverage", "lightgbm_config", "lightgbm")):
        raise ValueError("Coverage, runtime, or the LightGBM reference changed")
    original = baseline["graphsage_config"]
    if original.get("positive_class_weight", 1.0) != 1.0 or original.get("message_history_days") is not None:
        raise ValueError("Expected the original unweighted GraphSAGE with cumulative message history")
    name = validation["selected_graphsage_variant"]
    candidate = validation["graphsage"][name]
    if (selected["graphsage_config"] != candidate["config"] or candidate["config"]["message_history_days"] != 7
            or selected["graphsage"]["model_version"] != f"amlsim-24k-graphsage-{name}"):
        raise ValueError("Expected the validation-selected seven-day GraphSAGE configuration")
    models = {"lightgbm": baseline["lightgbm"], "original_graphsage": baseline["graphsage"],
              "selected_graphsage": selected["graphsage"]}
    cohort_keys = ("dataset_id", "currency", "feature_version", "boundaries", "scored_count",
                   "eligible_count", "positive_count", "review_budget", "reviewed_count")
    reference = models["lightgbm"]
    if reference["review_budget"] != 100 or reference["reviewed_count"] != 100 or candidate["metrics"]["review_budget"] != 100:
        raise ValueError("Expected a review budget of 100 throughout")
    for metrics in models.values():
        if any(metrics[key] != reference[key] for key in cohort_keys):
            raise ValueError("Models must share the same frozen test cohort and review budget")
    return {
        "cohort": {key: reference[key] for key in cohort_keys},
        "selected_graphsage_config": candidate["config"],
        "models": {model: {
            "average_precision": metrics["average_precision"],
            "precision_at_100": metrics["precision_at_k"], "recall_at_100": metrics["recall_at_k"],
            "positives_at_100": round(metrics["precision_at_k"] * metrics["reviewed_count"]),
        } for model, metrics in models.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=external_path)
    parser.add_argument("selected", type=external_path)
    parser.add_argument("validation", type=external_path)
    args = parser.parse_args()
    baseline, selected, validation = (json.loads(path.read_bytes()) for path in (args.baseline, args.selected, args.validation))
    print(json.dumps(compare(baseline, selected, validation, file_info(args.validation)["sha256"]), indent=2))


if __name__ == "__main__":
    main()
