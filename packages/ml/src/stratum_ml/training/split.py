"""Chronological cohorts and point-in-time label selection for supervised ML."""

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from stratum_ml.features import FEATURE_VERSION, AccountFeatureBatch, AccountFeatureRow, TimestampKey
from stratum_ml.graphs.snapshot import utc_timestamp_key


LabelStatus = Literal["confirmed_positive", "confirmed_negative", "unknown", "disputed"]
_CONFIRMED_TARGETS = {"confirmed_positive": 1, "confirmed_negative": 0}


@dataclass(frozen=True, slots=True)
class AccountLabel:
    dataset_id: str
    snapshot_id: str
    account_id: str
    available_at: str
    status: LabelStatus

    def __post_init__(self) -> None:
        if self.status not in ("confirmed_positive", "confirmed_negative", "unknown", "disputed"):
            raise ValueError(f"Unsupported account label status: {self.status!r}")


@dataclass(frozen=True, slots=True)
class SplitBoundaries:
    validation_start: str
    test_start: str
    evaluation_end: str


@dataclass(frozen=True, slots=True)
class SplitExample:
    snapshot_id: str
    as_of: str
    features: AccountFeatureRow
    label: AccountLabel | None

    @property
    def target(self) -> int | None:
        return _CONFIRMED_TARGETS.get(self.label.status) if self.label is not None else None


@dataclass(frozen=True, slots=True)
class SplitPartition:
    examples: tuple[SplitExample, ...]

    @property
    def supervised_examples(self) -> tuple[SplitExample, ...]:
        return tuple(example for example in self.examples if example.target is not None)


@dataclass(frozen=True, slots=True)
class ChronologicalSplit:
    dataset_id: str
    currency: str
    feature_version: str
    boundaries: SplitBoundaries
    train: SplitPartition
    validation: SplitPartition
    test: SplitPartition


def _index_labels(
    labels: Iterable[AccountLabel], dataset_id: str
) -> dict[tuple[str, str], dict[TimestampKey, AccountLabel]]:
    histories: dict[tuple[str, str], dict[TimestampKey, AccountLabel]] = defaultdict(dict)
    for label in labels:
        if label.dataset_id != dataset_id:
            raise ValueError(f"Label belongs to a different dataset: {label.dataset_id!r}")
        history = histories[label.snapshot_id, label.account_id]
        available_at = utc_timestamp_key(label.available_at)
        if history.setdefault(available_at, label) != label:
            raise ValueError(
                f"Conflicting labels for account {label.account_id!r} in snapshot {label.snapshot_id!r} "
                f"at {label.available_at!r}"
            )
    return histories


def build_chronological_split(
    batches: Iterable[AccountFeatureBatch],
    labels: Iterable[AccountLabel],
    *,
    boundaries: SplitBoundaries,
) -> ChronologicalSplit:
    """Group feature rows by cutoff and attach the latest label before each cohort freezes.

    Validation and test start times belong to the new partition. The next
    boundary is exclusive for both snapshot cutoffs and label availability.
    Labels can arrive after their snapshot cutoff and remain separate targets.
    """
    validation_start = utc_timestamp_key(boundaries.validation_start)
    test_start = utc_timestamp_key(boundaries.test_start)
    evaluation_end = utc_timestamp_key(boundaries.evaluation_end)
    if not validation_start < test_start < evaluation_end:
        raise ValueError("Expected validation_start < test_start < evaluation_end")

    ordered = sorted(
        ((utc_timestamp_key(batch.as_of), batch) for batch in batches),
        key=lambda item: (item[0], item[1].snapshot_id),
    )
    if not ordered:
        raise ValueError("At least one account feature batch is required")
    dataset_id = ordered[0][1].dataset_id
    currency = ordered[0][1].currency
    histories = _index_labels(labels, dataset_id)
    label_deadlines = (validation_start, test_start, evaluation_end)
    partitions: tuple[list[SplitExample], list[SplitExample], list[SplitExample]] = ([], [], [])
    seen_snapshots = set()

    for as_of, batch in ordered:
        if batch.dataset_id != dataset_id or batch.currency != currency:
            raise ValueError("Split requires feature batches from one dataset and currency")
        if batch.feature_version != FEATURE_VERSION:
            raise ValueError(f"Unsupported feature registry version: {batch.feature_version!r}")
        if as_of >= evaluation_end:
            raise ValueError(f"Snapshot {batch.snapshot_id!r} is at or after evaluation_end")
        if batch.snapshot_id in seen_snapshots:
            raise ValueError(f"Duplicate feature snapshot: {batch.snapshot_id!r}")
        seen_snapshots.add(batch.snapshot_id)

        partition_index = bisect_right((validation_start, test_start), as_of)
        deadline = label_deadlines[partition_index]
        account_ids = set()
        for row in sorted(batch.rows, key=lambda row: row.account_id):
            if row.account_id in account_ids:
                raise ValueError(f"Duplicate account {row.account_id!r} in snapshot {batch.snapshot_id!r}")
            account_ids.add(row.account_id)

            history = histories.pop((batch.snapshot_id, row.account_id), {})
            latest = max((time for time in history if time < deadline), default=None)
            label = history[latest] if latest is not None else None
            partitions[partition_index].append(SplitExample(batch.snapshot_id, batch.as_of, row, label))

    if histories:
        snapshot_id, account_id = next(iter(histories))
        raise ValueError(f"Label for account {account_id!r} in snapshot {snapshot_id!r} has no feature row")

    train, validation, test = (SplitPartition(tuple(examples)) for examples in partitions)
    return ChronologicalSplit(dataset_id, currency, FEATURE_VERSION, boundaries, train, validation, test)
