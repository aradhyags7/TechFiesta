"""Timestamp and data normalization between raw ingestion and validation."""

from collections import Counter
import copy
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Sequence

from stratum_data.validation import (
    QuarantinedRecord,
    QualityReport,
    ValidationErrorDetail,
    validate_transaction_batch,
)


class TimestampNormalizationError(ValueError):
    """Raised when a timestamp cannot be unambiguously converted to UTC Z."""


@dataclass(frozen=True)
class NormalizedRecord:
    """Tracks a normalized record alongside its unmodified raw source record."""

    index: int
    raw_record: Any
    normalized_record: Any
    original_timestamp: Any
    normalized_timestamp: str | None


@dataclass(frozen=True)
class NormalizationBatchResult:
    """Result of normalizing and validating a batch of raw transaction records."""

    valid_records: list[dict[str, Any]]
    normalized_records: tuple[NormalizedRecord, ...]
    quality_report: QualityReport


def normalize_timestamp_to_utc(value: Any) -> str:
    """Convert a timezone-aware ISO 8601 timestamp string to UTC 'Z' format.

    Raises TimestampNormalizationError for non-string, unparseable, date-only,
    or naive (missing timezone) values. Never invents a timezone.
    """
    if not isinstance(value, str) or len(value) == 0:
        raise TimestampNormalizationError(
            "must be a non-empty timezone-aware ISO-8601 string"
        )

    if "T" not in value and "t" not in value and " " not in value:
        raise TimestampNormalizationError(
            "must include a time component and timezone offset"
        )

    parse_input = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(parse_input)
    except ValueError as exc:
        raise TimestampNormalizationError(
            "must be a valid ISO-8601 date-time"
        ) from exc

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise TimestampNormalizationError(
            "timestamp is missing timezone offset (ambiguous)"
        )

    utc_dt = parsed.astimezone(timezone.utc)
    return utc_dt.isoformat().replace("+00:00", "Z")


def normalize_and_validate_transactions(
    records: Sequence[Any],
) -> NormalizationBatchResult:
    """Normalize timezone-aware timestamps to UTC 'Z' and validate the batch.

    Preserves original raw records, original timestamp strings, record indexes,
    and source order. Keeps integer amounts and original currency values
    untouched. Quarantines invalid or ambiguous timestamps without dropping
    records, and delegates schema validation to validate_transaction_batch.
    """
    quarantined_by_index: list[QuarantinedRecord] = []
    failure_counter: Counter[tuple[str, str]] = Counter()

    to_validate: list[Any] = []
    to_validate_meta: list[NormalizedRecord] = []
    all_normalized: list[NormalizedRecord] = []

    for idx, raw_record in enumerate(records):
        raw_copy = copy.deepcopy(raw_record)

        if isinstance(raw_record, dict) and "timestamp" in raw_record:
            original_ts = raw_record["timestamp"]
            try:
                normalized_ts = normalize_timestamp_to_utc(original_ts)
            except TimestampNormalizationError as exc:
                err = ValidationErrorDetail("timestamp", str(exc))
                quarantined_by_index.append(
                    QuarantinedRecord(
                        index=idx,
                        record=raw_copy,
                        errors=(err,),
                    )
                )
                failure_counter[(err.field, err.reason)] += 1
                all_normalized.append(
                    NormalizedRecord(
                        index=idx,
                        raw_record=raw_copy,
                        normalized_record=None,
                        original_timestamp=original_ts,
                        normalized_timestamp=None,
                    )
                )
                continue

            normalized_copy = copy.deepcopy(raw_record)
            normalized_copy["timestamp"] = normalized_ts
            meta = NormalizedRecord(
                index=idx,
                raw_record=raw_copy,
                normalized_record=normalized_copy,
                original_timestamp=original_ts,
                normalized_timestamp=normalized_ts,
            )
        else:
            meta = NormalizedRecord(
                index=idx,
                raw_record=raw_copy,
                normalized_record=copy.deepcopy(raw_record),
                original_timestamp=None,
                normalized_timestamp=None,
            )

        all_normalized.append(meta)
        to_validate.append(meta.normalized_record)
        to_validate_meta.append(meta)

    valid_records, validation_report = validate_transaction_batch(to_validate)

    for q_rec in validation_report.invalid_records:
        origin_meta = to_validate_meta[q_rec.index]
        quarantined_by_index.append(
            QuarantinedRecord(
                index=origin_meta.index,
                record=origin_meta.raw_record,
                errors=q_rec.errors,
            )
        )
        for err in q_rec.errors:
            failure_counter[(err.field, err.reason)] += 1

    quarantined_by_index.sort(key=lambda item: item.index)
    sorted_failures = dict(sorted(failure_counter.items(), key=lambda item: item[0]))

    combined_report = QualityReport(
        total_count=len(records),
        valid_count=len(valid_records),
        invalid_count=len(quarantined_by_index),
        failure_counts=sorted_failures,
        invalid_records=tuple(quarantined_by_index),
    )

    return NormalizationBatchResult(
        valid_records=valid_records,
        normalized_records=tuple(all_normalized),
        quality_report=combined_report,
    )
