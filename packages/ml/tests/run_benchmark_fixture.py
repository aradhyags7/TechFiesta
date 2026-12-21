"""Exercise the account benchmark using the synthetic chronological fixture."""

import json
from dataclasses import asdict

from stratum_ml.baselines.lightgbm import LightGBMConfig
from stratum_ml.evaluation.benchmark import run_account_benchmark
from stratum_ml.training.graphsage import GraphSAGEConfig
from synthetic_split_fixture import load_label_fixture, load_snapshot_fixture


def run_fixture():
    snapshots, batches, boundaries = load_snapshot_fixture()
    return run_account_benchmark(
        zip(snapshots, batches, strict=True),
        load_label_fixture(),
        dataset_version="chronological-fixture-v1",
        boundaries=boundaries,
        review_budget=1,
        lightgbm_version="lightgbm-fixture-v1",
        graphsage_version="graphsage-fixture-v1",
        lightgbm_config=LightGBMConfig(boosting_rounds=12, min_data_in_leaf=1, min_data_in_bin=1),
        graphsage_config=GraphSAGEConfig(embedding_dim=4),
    )


if __name__ == "__main__":
    print(json.dumps(asdict(run_fixture()), indent=2, allow_nan=False))
