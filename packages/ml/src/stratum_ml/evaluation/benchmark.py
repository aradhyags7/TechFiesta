"""Run the supervised tabular and graph comparison on one chronological cohort."""

from collections.abc import Iterable
from dataclasses import dataclass

from stratum_ml.baselines.lightgbm import LightGBMConfig, score_lightgbm, train_lightgbm
from stratum_ml.evaluation.preflight import SplitCoverage, summarize_split_coverage
from stratum_ml.evaluation.ranking import RankingMetrics, evaluate_test_ranking
from stratum_ml.features import AccountFeatureBatch
from stratum_ml.graphs.account_graph import build_account_graph
from stratum_ml.graphs.snapshot import TransactionSnapshot, utc_timestamp_key
from stratum_ml.training.graphsage import GraphSAGEConfig, score_graphsage, train_graphsage
from stratum_ml.training.split import AccountLabel, SplitBoundaries, build_chronological_split


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    dataset_version: str
    coverage: SplitCoverage
    lightgbm_config: LightGBMConfig
    graphsage_config: GraphSAGEConfig
    lightgbm: RankingMetrics
    graphsage: RankingMetrics


def run_account_benchmark(
    inputs: Iterable[tuple[TransactionSnapshot, AccountFeatureBatch]],
    labels: Iterable[AccountLabel],
    *,
    dataset_version: str,
    boundaries: SplitBoundaries,
    review_budget: int,
    lightgbm_version: str,
    graphsage_version: str,
    lightgbm_config: LightGBMConfig = LightGBMConfig(),
    graphsage_config: GraphSAGEConfig = GraphSAGEConfig(),
) -> BenchmarkReport:
    """Fit fixed model configurations on train and score every test observation.

    The caller supplies approved point-in-time inputs and keeps the manifest
    and label provenance in the local run record. Validation enters the
    coverage report only. The report contains aggregate counts and metrics.
    """
    if not dataset_version.strip():
        raise ValueError("A dataset version is required")
    if type(review_budget) is not int or review_budget < 1:
        raise ValueError("Review budget must be a positive integer")
    if not lightgbm_version.strip() or not graphsage_version.strip():
        raise ValueError("A model version is required for each benchmark model")

    snapshots = {}
    batches = {}
    for snapshot, batch in inputs:
        if (
            snapshot.dataset_id != batch.dataset_id
            or snapshot.snapshot_id != batch.snapshot_id
            or utc_timestamp_key(snapshot.as_of) != utc_timestamp_key(batch.as_of)
        ):
            raise ValueError("Benchmark features must match the snapshot dataset, ID, and cutoff")
        if batch.snapshot_id in batches:
            raise ValueError(f"Duplicate benchmark snapshot: {batch.snapshot_id!r}")
        snapshots[batch.snapshot_id] = snapshot
        batches[batch.snapshot_id] = batch

    split = build_chronological_split(batches.values(), labels, boundaries=boundaries)
    coverage = summarize_split_coverage(split)
    if not coverage.train.has_both_classes:
        raise ValueError("Benchmark training requires confirmed positive and negative examples")
    if not coverage.test.rows:
        raise ValueError("The chronological test partition is empty")

    train_ids = dict.fromkeys(example.snapshot_id for example in split.train.supervised_examples)
    test_ids = dict.fromkeys(example.snapshot_id for example in split.test.examples)
    training_graphs = [build_account_graph(snapshots[snapshot_id], batches[snapshot_id]) for snapshot_id in train_ids]
    test_graphs = [build_account_graph(snapshots[snapshot_id], batches[snapshot_id]) for snapshot_id in test_ids]

    lightgbm = train_lightgbm(split, model_version=lightgbm_version, config=lightgbm_config)
    graphsage = train_graphsage(training_graphs, split, model_version=graphsage_version, config=graphsage_config)
    return BenchmarkReport(
        dataset_version=dataset_version,
        coverage=coverage,
        lightgbm_config=lightgbm.config,
        graphsage_config=graphsage.config,
        lightgbm=evaluate_test_ranking(
            split, (score_lightgbm(lightgbm, batches[snapshot_id]) for snapshot_id in test_ids),
            review_budget=review_budget,
        ),
        graphsage=evaluate_test_ranking(
            split, (score_graphsage(graphsage, graph) for graph in test_graphs), review_budget=review_budget,
        ),
    )
