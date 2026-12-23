"""JSON transaction dataset ingestion connected to canonical batch validation."""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from stratum_data.validation import QualityReport, validate_transaction_batch


class IngestionError(Exception):
    """Raised when a source dataset file cannot be read as a JSON array."""


@dataclass(frozen=True)
class RawBatch:
    """Raw records loaded from a source JSON file preserving original order."""

    source_path: Path
    records: tuple[Any, ...]


def load_json_transactions(path: str | Path) -> RawBatch:
    """Read a JSON array of transaction records without modifying the source file."""
    source_path = Path(path)
    if not source_path.exists():
        raise IngestionError(f"Source file not found: {source_path}")
    if not source_path.is_file():
        raise IngestionError(f"Source path is not a file: {source_path}")

    try:
        raw_text = source_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise IngestionError(f"Unable to read source file {source_path}: {exc}") from exc

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise IngestionError(f"Malformed JSON in {source_path}: {exc.msg}") from exc

    if not isinstance(payload, list):
        raise IngestionError(
            f"Invalid top-level JSON structure in {source_path}: expected array, got {type(payload).__name__}"
        )

    return RawBatch(source_path=source_path, records=tuple(payload))


def ingest_json_transactions(
    path: str | Path,
) -> tuple[list[dict[str, Any]], QualityReport]:
    """Load a JSON transaction array and validate it via validate_transaction_batch."""
    batch = load_json_transactions(path)
    return validate_transaction_batch(batch.records)
