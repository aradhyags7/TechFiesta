"""Aggregate feature and label coverage before fitting a chronological split."""

from collections import Counter
from dataclasses import dataclass

from stratum_ml.features import FEATURE_NAMES, FEATURE_VERSION
from stratum_ml.training.split import ChronologicalSplit, SplitBoundaries, SplitPartition


@dataclass(frozen=True, slots=True)
class PartitionCoverage:
    rows: int
    accounts: int
    snapshots: int
    confirmed_positive: int
    confirmed_negative: int
    unknown: int
    disputed: int
    unavailable: int
    missing_by_feature: dict[str, int]

    @property
    def has_both_classes(self) -> bool:
        return self.confirmed_positive > 0 and self.confirmed_negative > 0


@dataclass(frozen=True, slots=True)
class SplitCoverage:
    dataset_id: str
    currency: str
    feature_version: str
    boundaries: SplitBoundaries
    unique_accounts: int
    train: PartitionCoverage
    validation: PartitionCoverage
    test: PartitionCoverage


def _coverage(partition: SplitPartition) -> PartitionCoverage:
    statuses = Counter()
    missing = dict.fromkeys(FEATURE_NAMES, 0)
    accounts = set()
    snapshots = set()
    for example in partition.examples:
        accounts.add(example.features.account_id)
        snapshots.add(example.snapshot_id)
        statuses[example.label.status if example.label is not None else "unavailable"] += 1
        for name, value in zip(FEATURE_NAMES, example.features.values, strict=True):
            if value is None:
                missing[name] += 1
    return PartitionCoverage(
        rows=len(partition.examples), accounts=len(accounts), snapshots=len(snapshots),
        confirmed_positive=statuses["confirmed_positive"], confirmed_negative=statuses["confirmed_negative"],
        unknown=statuses["unknown"], disputed=statuses["disputed"], unavailable=statuses["unavailable"],
        missing_by_feature=missing,
    )


def summarize_split_coverage(split: ChronologicalSplit) -> SplitCoverage:
    """Report aggregate counts after the existing label-availability rules apply."""
    if split.feature_version != FEATURE_VERSION:
        raise ValueError(f"Unsupported feature registry version: {split.feature_version!r}")

    accounts = {
        example.features.account_id
        for partition in (split.train, split.validation, split.test)
        for example in partition.examples
    }
    return SplitCoverage(
        dataset_id=split.dataset_id, currency=split.currency, feature_version=split.feature_version,
        boundaries=split.boundaries, unique_accounts=len(accounts),
        train=_coverage(split.train), validation=_coverage(split.validation), test=_coverage(split.test),
    )
