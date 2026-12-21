"""Compare account rankings on the frozen chronological test cohort."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import groupby
from typing import TYPE_CHECKING

from stratum_ml.graphs.snapshot import utc_timestamp_key
from stratum_ml.training.split import ChronologicalSplit, SplitBoundaries

if TYPE_CHECKING:
    from stratum_ml.baselines.lightgbm import LightGBMScoreBatch
    from stratum_ml.training.graphsage import GraphSAGEScoreBatch


@dataclass(frozen=True, slots=True)
class RankingMetrics:
    dataset_id: str
    currency: str
    feature_version: str
    model_version: str
    boundaries: SplitBoundaries
    scored_count: int
    eligible_count: int
    positive_count: int
    review_budget: int
    reviewed_count: int
    average_precision: float | None
    precision_at_k: float | None
    recall_at_k: float | None


def evaluate_test_ranking(
    split: ChronologicalSplit,
    batches: Iterable[LightGBMScoreBatch | GraphSAGEScoreBatch],
    *,
    review_budget: int,
) -> RankingMetrics:
    """Evaluate one model using every test score and only confirmed binary targets."""
    if type(review_budget) is not int or review_budget < 1:
        raise ValueError("Review budget must be a positive integer")

    test_examples = split.test.examples
    if not test_examples:
        raise ValueError("The chronological test partition is empty")
    cutoffs = {example.snapshot_id: example.as_of for example in test_examples}
    pending = {(example.snapshot_id, example.features.account_id): example.target for example in test_examples}
    ranked = []
    model_version = None
    for batch in batches:
        if (batch.dataset_id, batch.currency, batch.feature_version) != (
            split.dataset_id, split.currency, split.feature_version
        ):
            raise ValueError("Scores must match the test dataset, currency, and feature registry")
        cutoff = cutoffs.get(batch.snapshot_id)
        if cutoff is None or utc_timestamp_key(batch.as_of) != utc_timestamp_key(cutoff):
            raise ValueError(f"Scores must match a test snapshot and cutoff: {batch.snapshot_id!r}")
        if model_version is None:
            model_version = batch.model_version
        if batch.model_version != model_version:
            raise ValueError("Provide scores from one model version per evaluation")

        for row in batch.rows:
            key = batch.snapshot_id, row.account_id
            if key not in pending:
                raise ValueError(f"Unexpected or duplicate test score for {key!r}")
            if not 0.0 <= row.score <= 1.0:
                raise ValueError(f"Expected a finite test score in [0, 1] for {key!r}")
            target = pending.pop(key)
            if target is not None:
                ranked.append((row.score, key, target))

    if pending or model_version is None:
        raise ValueError(f"Missing scores for {len(pending)} test rows")

    ranked.sort(key=lambda row: (-row[0], row[1]))
    positive_count = sum(target for _, _, target in ranked)
    average_precision = None
    if positive_count:
        average_precision = 0.0
        seen = true_positives = 0
        for _, tied_scores in groupby(ranked, key=lambda row: row[0]):
            group = list(tied_scores)
            group_positives = sum(target for _, _, target in group)
            seen += len(group)
            true_positives += group_positives
            average_precision += (group_positives / positive_count) * (true_positives / seen)

    reviewed = ranked[:review_budget]
    reviewed_positives = sum(target for _, _, target in reviewed)
    return RankingMetrics(
        dataset_id=split.dataset_id,
        currency=split.currency,
        feature_version=split.feature_version,
        model_version=model_version,
        boundaries=split.boundaries,
        scored_count=len(test_examples),
        eligible_count=len(ranked),
        positive_count=positive_count,
        review_budget=review_budget,
        reviewed_count=len(reviewed),
        average_precision=average_precision,
        precision_at_k=reviewed_positives / len(reviewed) if reviewed else None,
        recall_at_k=reviewed_positives / positive_count if positive_count else None,
    )
