"""Strict validators for canonical domain/transaction and domain/snapshot records."""

from datetime import datetime
import re
from typing import Any

from .models import ValidationErrorDetail, ValidationResult

SCHEMA_VERSION = "1.0.0"
MAX_AMOUNT_MINOR = 9007199254740991
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")

_TX_REQUIRED_FIELDS = frozenset(
    {
        "schema_version",
        "transaction_id",
        "source_account_id",
        "destination_account_id",
        "amount_minor",
        "currency",
        "timestamp",
        "dataset_id",
    }
)
_TX_OPTIONAL_FIELDS = frozenset({"channel"})
_TX_ALLOWED_FIELDS = _TX_REQUIRED_FIELDS | _TX_OPTIONAL_FIELDS

_SNAPSHOT_REQUIRED_FIELDS = frozenset(
    {
        "schema_version",
        "snapshot_id",
        "graph_id",
        "as_of",
    }
)
_SNAPSHOT_ALLOWED_FIELDS = _SNAPSHOT_REQUIRED_FIELDS


def _check_non_empty_string(
    record: dict[str, Any], field_name: str, errors: list[ValidationErrorDetail]
) -> None:
    value = record[field_name]
    if not isinstance(value, str) or len(value) < 1:
        errors.append(
            ValidationErrorDetail(field_name, "must be a non-empty string")
        )


def _check_schema_version(
    record: dict[str, Any], errors: list[ValidationErrorDetail]
) -> None:
    value = record["schema_version"]
    if not isinstance(value, str) or value != SCHEMA_VERSION:
        errors.append(
            ValidationErrorDetail(
                "schema_version", f"must equal '{SCHEMA_VERSION}'"
            )
        )


def _check_utc_timestamp(
    record: dict[str, Any], field_name: str, errors: list[ValidationErrorDetail]
) -> None:
    value = record[field_name]
    if not isinstance(value, str):
        errors.append(
            ValidationErrorDetail(field_name, "must be a UTC ISO-8601 string")
        )
        return
    if not value.endswith("Z"):
        errors.append(
            ValidationErrorDetail(field_name, "timestamp must end with 'Z' (UTC)")
        )
        return
    try:
        datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        errors.append(
            ValidationErrorDetail(field_name, "must be a valid ISO-8601 date-time")
        )


def _check_keys(
    record: dict[str, Any],
    required: frozenset[str],
    allowed: frozenset[str],
    errors: list[ValidationErrorDetail],
) -> None:
    keys = set(record.keys())
    for missing in sorted(required - keys):
        errors.append(ValidationErrorDetail(missing, "is required"))
    for extra in sorted(keys - allowed):
        errors.append(ValidationErrorDetail(extra, "is not allowed"))


def validate_transaction(record: Any) -> ValidationResult:
    """Validate a record against contracts/schemas/v1/domain/transaction.schema.json."""
    if not isinstance(record, dict):
        return ValidationResult(
            (ValidationErrorDetail("$", "record must be a JSON object"),)
        )

    errors: list[ValidationErrorDetail] = []
    _check_keys(record, _TX_REQUIRED_FIELDS, _TX_ALLOWED_FIELDS, errors)

    if "schema_version" in record:
        _check_schema_version(record, errors)

    for id_field in (
        "transaction_id",
        "source_account_id",
        "destination_account_id",
        "dataset_id",
    ):
        if id_field in record:
            _check_non_empty_string(record, id_field, errors)

    if "channel" in record:
        _check_non_empty_string(record, "channel", errors)

    if "amount_minor" in record:
        amount = record["amount_minor"]
        if isinstance(amount, bool) or not isinstance(amount, int):
            errors.append(
                ValidationErrorDetail("amount_minor", "must be an integer")
            )
        elif amount < 1 or amount > MAX_AMOUNT_MINOR:
            errors.append(
                ValidationErrorDetail(
                    "amount_minor",
                    f"must be between 1 and {MAX_AMOUNT_MINOR}",
                )
            )

    if "currency" in record:
        currency = record["currency"]
        if not isinstance(currency, str) or not _CURRENCY_RE.fullmatch(currency):
            errors.append(
                ValidationErrorDetail(
                    "currency", "must match uppercase 3-letter code '^[A-Z]{3}$'"
                )
            )

    if "timestamp" in record:
        _check_utc_timestamp(record, "timestamp", errors)

    return ValidationResult(tuple(errors))


def validate_snapshot(record: Any) -> ValidationResult:
    """Validate a record against contracts/schemas/v1/domain/snapshot.schema.json."""
    if not isinstance(record, dict):
        return ValidationResult(
            (ValidationErrorDetail("$", "record must be a JSON object"),)
        )

    errors: list[ValidationErrorDetail] = []
    _check_keys(record, _SNAPSHOT_REQUIRED_FIELDS, _SNAPSHOT_ALLOWED_FIELDS, errors)

    if "schema_version" in record:
        _check_schema_version(record, errors)

    for id_field in ("snapshot_id", "graph_id"):
        if id_field in record:
            _check_non_empty_string(record, id_field, errors)

    if "as_of" in record:
        _check_utc_timestamp(record, "as_of", errors)

    return ValidationResult(tuple(errors))
