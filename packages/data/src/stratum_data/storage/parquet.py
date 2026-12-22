"""Apache Arrow / Parquet storage for canonical domain/transaction records."""

from dataclasses import dataclass
import os
from pathlib import Path
import tempfile
from typing import Any, Sequence

from stratum_data.validation import validate_transaction

SCHEMA_TITLE = "domain/transaction"
SCHEMA_VERSION = "1.0.0"

METADATA_SCHEMA_TITLE_KEY = b"stratum.schema_title"
METADATA_SCHEMA_VERSION_KEY = b"stratum.schema_version"

TRANSACTION_FIELD_SPECS: tuple[tuple[str, str, bool], ...] = (
    ("schema_version", "string", False),
    ("transaction_id", "string", False),
    ("source_account_id", "string", False),
    ("destination_account_id", "string", False),
    ("amount_minor", "int64", False),
    ("currency", "string", False),
    ("timestamp", "string", False),
    ("dataset_id", "string", False),
    ("channel", "string", True),
)


class StorageError(Exception):
    """Raised when canonical transaction storage fails."""


class ParquetDependencyError(StorageError):
    """Raised when PyArrow is required but not installed."""


@dataclass(frozen=True)
class ParquetWriteResult:
    """Metadata describing a stored canonical transaction Parquet file."""

    path: Path
    record_count: int
    file_size_bytes: int
    schema_version: str


def _require_pyarrow() -> tuple[Any, Any]:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ModuleNotFoundError as exc:
        raise ParquetDependencyError(
            "PyArrow is required for Parquet storage. Install 'pyarrow>=15.0'."
        ) from exc
    return pa, pq


def build_transaction_arrow_schema() -> Any:
    """Return the explicit PyArrow schema matching domain/transaction 1.0.0."""
    pa, _ = _require_pyarrow()
    fields = [
        pa.field("schema_version", pa.string(), nullable=False),
        pa.field("transaction_id", pa.string(), nullable=False),
        pa.field("source_account_id", pa.string(), nullable=False),
        pa.field("destination_account_id", pa.string(), nullable=False),
        pa.field("amount_minor", pa.int64(), nullable=False),
        pa.field("currency", pa.string(), nullable=False),
        pa.field("timestamp", pa.string(), nullable=False),
        pa.field("dataset_id", pa.string(), nullable=False),
        pa.field("channel", pa.string(), nullable=True),
    ]
    metadata = {
        METADATA_SCHEMA_TITLE_KEY: SCHEMA_TITLE.encode("utf-8"),
        METADATA_SCHEMA_VERSION_KEY: SCHEMA_VERSION.encode("utf-8"),
    }
    return pa.schema(fields, metadata=metadata)


def _validate_records_for_storage(records: Sequence[dict[str, Any]]) -> None:
    for idx, record in enumerate(records):
        result = validate_transaction(record)
        if not result.is_valid:
            details = "; ".join(f"{e.field}: {e.reason}" for e in result.errors)
            raise StorageError(
                f"Cannot store invalid canonical transaction at index {idx}: {details}"
            )


def _records_to_table(records: Sequence[dict[str, Any]]) -> Any:
    pa, _ = _require_pyarrow()
    schema = build_transaction_arrow_schema()
    columns: dict[str, list[Any]] = {name: [] for name, _, _ in TRANSACTION_FIELD_SPECS}
    for record in records:
        columns["schema_version"].append(record["schema_version"])
        columns["transaction_id"].append(record["transaction_id"])
        columns["source_account_id"].append(record["source_account_id"])
        columns["destination_account_id"].append(record["destination_account_id"])
        columns["amount_minor"].append(record["amount_minor"])
        columns["currency"].append(record["currency"])
        columns["timestamp"].append(record["timestamp"])
        columns["dataset_id"].append(record["dataset_id"])
        columns["channel"].append(record.get("channel"))
    return pa.table(columns, schema=schema)


def write_transactions_parquet(
    records: Sequence[dict[str, Any]],
    path: str | Path,
    *,
    overwrite: bool = False,
) -> ParquetWriteResult:
    """Safely write validated canonical transactions to a Parquet file.

    Refuses to store invalid records. Refuses to overwrite existing files
    unless overwrite=True. Uses an atomic temp-file + os.replace write to
    avoid partial/corrupt output on failure.
    """
    _validate_records_for_storage(records)
    _, pq = _require_pyarrow()

    target = Path(path)
    if target.exists() and not overwrite:
        raise StorageError(
            f"Target Parquet file already exists: {target}. Pass overwrite=True to replace it."
        )

    table = _records_to_table(records)
    target.parent.mkdir(parents=True, exist_ok=True)

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=target.parent,
            prefix=f".{target.stem}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
        pq.write_table(table, tmp_path)
        os.replace(tmp_path, target)
        tmp_path = None
    except Exception as exc:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        if isinstance(exc, StorageError):
            raise
        raise StorageError(f"Failed to write Parquet file {target}: {exc}") from exc

    return ParquetWriteResult(
        path=target,
        record_count=len(records),
        file_size_bytes=target.stat().st_size,
        schema_version=SCHEMA_VERSION,
    )


def _verify_table_schema(table: Any, source: Path) -> str:
    expected = build_transaction_arrow_schema()
    actual = table.schema

    if [f.name for f in actual] != [f.name for f in expected]:
        raise StorageError(f"Incompatible Parquet schema columns in {source}")

    for actual_field, expected_field in zip(actual, expected):
        if actual_field.type != expected_field.type:
            raise StorageError(
                f"Incompatible type for column '{actual_field.name}' in {source}: "
                f"expected {expected_field.type}, got {actual_field.type}"
            )
        if actual_field.nullable != expected_field.nullable:
            raise StorageError(
                f"Incompatible nullability for column '{actual_field.name}' in {source}"
            )

    metadata = actual.metadata or {}
    version_bytes = metadata.get(METADATA_SCHEMA_VERSION_KEY)
    if version_bytes is None:
        raise StorageError(f"Missing schema version metadata in {source}")
    version = version_bytes.decode("utf-8")
    if version != SCHEMA_VERSION:
        raise StorageError(
            f"Unsupported schema version '{version}' in {source}; expected '{SCHEMA_VERSION}'"
        )
    return version


def read_transactions_parquet(
    path: str | Path,
) -> tuple[list[dict[str, Any]], ParquetWriteResult]:
    """Read canonical transactions from a Parquet file and verify schema metadata."""
    _, pq = _require_pyarrow()
    source = Path(path)
    if not source.exists() or not source.is_file():
        raise StorageError(f"Parquet file not found: {source}")

    try:
        table = pq.read_table(source)
    except Exception as exc:
        raise StorageError(f"Failed to read Parquet file {source}: {exc}") from exc

    version = _verify_table_schema(table, source)
    raw_rows = table.to_pylist()
    records: list[dict[str, Any]] = []
    for row in raw_rows:
        tx = dict(row)
        if tx.get("channel") is None:
            tx.pop("channel", None)
        records.append(tx)

    meta = ParquetWriteResult(
        path=source,
        record_count=len(records),
        file_size_bytes=source.stat().st_size,
        schema_version=version,
    )
    return records, meta
