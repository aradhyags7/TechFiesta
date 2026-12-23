"""Transaction deduplication and deterministic UTC ordering."""

from collections import defaultdict
import copy
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Sequence


@dataclass(frozen=True)
class TrackedTransaction:
    """Canonical transaction paired with source provenance and tie metadata."""

    index: int
    record: dict[str, Any]
    timestamp_utc: datetime
    is_ambiguous_timestamp: bool


@dataclass(frozen=True)
class DuplicateEntry:
    """Exact duplicate record suppressed after retaining the first occurrence."""

    key: tuple[str, str]
    duplicate_index: int
    retained_index: int
    record: dict[str, Any]


@dataclass(frozen=True)
class ConflictEntry:
    """All occurrences sharing a dedup key with conflicting transaction data."""

    key: tuple[str, str]
    indexes: tuple[int, ...]
    records: tuple[dict[str, Any], ...]
    reason: str


@dataclass(frozen=True)
class DeduplicationAndOrderResult:
    """Traceable outcome of deduplicating and ordering valid transactions."""

    ordered_records: list[dict[str, Any]]
    tracked_records: tuple[TrackedTransaction, ...]
    duplicates: tuple[DuplicateEntry, ...]
    conflicts: tuple[ConflictEntry, ...]
    ambiguous_timestamp_groups: dict[str, tuple[int, ...]]
    input_count: int
    retained_count: int
    duplicate_count: int
    conflict_record_count: int


def _parse_utc_z(timestamp: str) -> datetime:
    if not isinstance(timestamp, str) or not timestamp.endswith("Z"):
        raise ValueError(f"Expected UTC 'Z' timestamp, got: {timestamp!r}")
    return datetime.fromisoformat(timestamp[:-1] + "+00:00")


def deduplicate_and_order_transactions(
    records: Sequence[dict[str, Any]],
    source_indexes: Sequence[int] | None = None,
) -> DeduplicationAndOrderResult:
    """Deduplicate by (dataset_id, transaction_id) and sort by UTC timestamp.

    - Identical duplicates: retain the first occurrence and report subsequent ones.
    - Conflicting duplicates: quarantine ALL occurrences; never pick one arbitrarily.
    - Ordering: ascending UTC timestamp, breaking ties by source index while
      flagging equal timestamps as chronologically ambiguous.
    - Does not mutate input records or add fields to canonical transaction dicts.
    """
    if source_indexes is not None and len(source_indexes) != len(records):
        raise ValueError("source_indexes length must match records length")

    resolved_indexes = (
        list(source_indexes) if source_indexes is not None else list(range(len(records)))
    )

    groups: dict[tuple[str, str], list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for src_idx, record in zip(resolved_indexes, records):
        key = (record["dataset_id"], record["transaction_id"])
        groups[key].append((src_idx, copy.deepcopy(record)))

    retained_raw: list[tuple[int, dict[str, Any], datetime]] = []
    duplicates: list[DuplicateEntry] = []
    conflicts: list[ConflictEntry] = []
    conflict_record_count = 0

    for key, entries in groups.items():
        first_idx, first_rec = entries[0]
        if all(rec == first_rec for _, rec in entries[1:]):
            retained_raw.append((first_idx, first_rec, _parse_utc_z(first_rec["timestamp"])))
            for dup_idx, dup_rec in entries[1:]:
                duplicates.append(
                    DuplicateEntry(
                        key=key,
                        duplicate_index=dup_idx,
                        retained_index=first_idx,
                        record=dup_rec,
                    )
                )
        else:
            conflict_record_count += len(entries)
            conflicts.append(
                ConflictEntry(
                    key=key,
                    indexes=tuple(idx for idx, _ in entries),
                    records=tuple(rec for _, rec in entries),
                    reason="conflicting records share deduplication key (dataset_id, transaction_id)",
                )
            )

    # Sort deterministically by UTC instant, then by original source index.
    retained_raw.sort(key=lambda item: (item[2], item[0]))
    duplicates.sort(key=lambda item: item.duplicate_index)
    conflicts.sort(key=lambda item: item.indexes[0])

    # Identify tied UTC instants among retained records.
    ts_groups: dict[datetime, list[int]] = defaultdict(list)
    for src_idx, _, parsed_dt in retained_raw:
        ts_groups[parsed_dt].append(src_idx)

    tied_instants = {dt for dt, idxs in ts_groups.items() if len(idxs) > 1}
    ambiguous_timestamp_groups: dict[str, tuple[int, ...]] = {
        dt.isoformat().replace("+00:00", "Z"): tuple(idxs)
        for dt, idxs in sorted(ts_groups.items(), key=lambda item: item[0])
        if len(idxs) > 1
    }

    tracked_records = tuple(
        TrackedTransaction(
            index=src_idx,
            record=rec,
            timestamp_utc=parsed_dt,
            is_ambiguous_timestamp=parsed_dt in tied_instants,
        )
        for src_idx, rec, parsed_dt in retained_raw
    )
    ordered_records = [copy.deepcopy(item.record) for item in tracked_records]

    return DeduplicationAndOrderResult(
        ordered_records=ordered_records,
        tracked_records=tracked_records,
        duplicates=tuple(duplicates),
        conflicts=tuple(conflicts),
        ambiguous_timestamp_groups=ambiguous_timestamp_groups,
        input_count=len(records),
        retained_count=len(ordered_records),
        duplicate_count=len(duplicates),
        conflict_record_count=conflict_record_count,
    )
