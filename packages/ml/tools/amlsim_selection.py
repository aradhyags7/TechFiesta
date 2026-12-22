"""Read the selected standalone model from an AMLSim validation report."""


def selected_graphsage(report, hashes, review_budget):
    mode = report["mode"]
    if mode == "amlsim_graphsage_validation_only" and report["provenance_sha256"] == hashes:
        name = report["selected_graphsage_variant"]
        candidate = report["graphsage"][name]
        config = candidate["config"]
    elif mode == "amlsim_top100_validation_only" and report["input_sha256"] == hashes:
        name = report["best_standalone_graphsage"]
        candidate = report["results"][name]
        if "graphsage_rank_weight" in candidate:
            raise ValueError("Expected a standalone GraphSAGE selection")
        config = candidate["graphsage_config"]
    else:
        raise ValueError("GraphSAGE selection must come from validation on these frozen inputs")
    if candidate["metrics"]["review_budget"] != review_budget:
        raise ValueError("GraphSAGE selection used a different review budget")
    return name, config
