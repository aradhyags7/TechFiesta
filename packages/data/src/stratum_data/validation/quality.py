"""Batch validation quality reporting reusing canonical validators."""

from collections import Counter
from dataclasses import dataclass
from typing import Any, Sequence

from .models import ValidationErrorDetail
from .validators import validate_transaction


@dataclass(frozen=True)
class QuarantinedRecord:
    """Invalid record preserved with its batch index and structured errors."""

    index: int
    record: Any
    errors: tuple[ValidationErrorDetail, ...]


@dataclass(frozen=True)
class QualityReport:
    """Deterministic summary of validating a transaction batch."""

    total_count: int
    valid_count: int
    invalid_count: int
    failure_counts: dict[tuple[str, str], int]
    invalid_records: tuple[QuarantinedRecord, ...]


def validate_transaction_batch(
    records: Sequence[Any],
) -> tuple[list[dict[str, Any]], QualityReport]:
    """Validate a sequence of transaction records using validate_transaction.

    Returns a tuple of (valid_records, quality_report). Invalid records are
    preserved in quality_report.invalid_records with their original index.
    """
    valid_records: list[dict[str, Any]] = []
    invalid_records: list[QuarantinedRecord] = []
    counter: Counter[tuple[str, str]] = Counter()

    for idx, record in enumerate(records):
        result = validate_transaction(record)
        if result.is_valid:
            valid_records.append(record)
        else:
            invalid_records.append(
                QuarantinedRecord(
                    index=idx,
                    record=record,
                    errors=result.errors,
                )
            )
            for err in result.errors:
                counter[(err.field, err.reason)] += 1

    sorted_failures = dict(sorted(counter.items(), key=lambda item: item[0]))
    report = QualityReport(
        total_count=len(records),
        valid_count=len(valid_records),
        invalid_count=len(invalid_records),
        failure_counts=sorted_failures,
        invalid_records=tuple(invalid_records),
    )
    return valid_records, report
