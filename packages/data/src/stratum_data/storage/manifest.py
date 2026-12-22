"""Versioned dataset manifests and immutable point-in-time snapshots."""

from dataclasses import asdict, dataclass, field
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Sequence

from stratum_data.validation import validate_snapshot, validate_transaction

from .parquet import (
    SCHEMA_VERSION as TX_SCHEMA_VERSION,
    StorageError,
    read_transactions_parquet,
    write_transactions_parquet,
)

MANIFEST_VERSION = "1.0.0"
SNAPSHOT_SCHEMA_VERSION = "1.0.0"
SNAPSHOT_METADATA_VERSION = "1.0.0"


class SnapshotExistsError(StorageError):
    """Raised when attempting to overwrite an immutable snapshot."""


def compute_file_sha256(path: str | Path) -> str:
    """Compute the uppercase SHA-256 hex digest of a file."""
    file_path = Path(path)
    if not file_path.exists() or not file_path.is_file():
        raise StorageError(f"File not found for hashing: {file_path}")
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _atomic_write_json(payload: dict[str, Any], target: Path, *, overwrite: bool) -> None:
    if target.exists() and not overwrite:
        raise StorageError(f"Target file already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        content = json.dumps(payload, indent=2, sort_keys=True) + "\n"
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.stem}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_file.write(content)
            tmp_path = Path(tmp_file.name)
        os.replace(tmp_path, target)
        tmp_path = None
    except Exception as exc:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        if isinstance(exc, StorageError):
            raise
        raise StorageError(f"Failed to write JSON file {target}: {exc}") from exc


def _parse_utc_z(value: Any, field_name: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise StorageError(f"{field_name} must be a UTC ISO-8601 string ending in 'Z'")
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise StorageError(f"{field_name} is not a valid ISO-8601 date-time") from exc


@dataclass(frozen=True)
class DatasetManifest:
    """Versioned dataset provenance manifest."""

    manifest_version: str
    dataset_id: str
    dataset_version: str
    mapping_id: str
    mapping_version: str
    transaction_schema_version: str
    source_path: str
    source_sha256: str
    artifact_path: str
    artifact_sha256: str | None
    record_count: int
    input_versions: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def content_sha256(self) -> str:
        """Return deterministic SHA-256 digest of the manifest content."""
        canonical = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest().upper()


def build_dataset_manifest(
    *,
    dataset_id: str,
    dataset_version: str,
    mapping_id: str,
    mapping_version: str,
    source_path: str,
    source_sha256: str,
    artifact_path: str,
    record_count: int,
    artifact_sha256: str | None = None,
    transaction_schema_version: str = TX_SCHEMA_VERSION,
    input_versions: dict[str, str] | None = None,
) -> DatasetManifest:
    """Construct a versioned DatasetManifest with sorted input_versions."""
    if not dataset_id or not dataset_version:
        raise StorageError("dataset_id and dataset_version must be non-empty")
    if not mapping_id or not mapping_version:
        raise StorageError("mapping_id and mapping_version must be non-empty")
    if record_count < 0:
        raise StorageError("record_count cannot be negative")
    return DatasetManifest(
        manifest_version=MANIFEST_VERSION,
        dataset_id=dataset_id,
        dataset_version=dataset_version,
        mapping_id=mapping_id,
        mapping_version=mapping_version,
        transaction_schema_version=transaction_schema_version,
        source_path=source_path,
        source_sha256=source_sha256.upper(),
        artifact_path=artifact_path,
        artifact_sha256=artifact_sha256.upper() if artifact_sha256 else None,
        record_count=record_count,
        input_versions=dict(sorted((input_versions or {}).items())),
    )


def write_manifest(
    manifest: DatasetManifest,
    path: str | Path,
    *,
    overwrite: bool = False,
) -> Path:
    """Atomically write a DatasetManifest JSON file."""
    target = Path(path)
    _atomic_write_json(manifest.to_dict(), target, overwrite=overwrite)
    return target


def read_manifest(path: str | Path) -> DatasetManifest:
    """Load and validate a DatasetManifest JSON file."""
    source = Path(path)
    if not source.exists() or not source.is_file():
        raise StorageError(f"Manifest file not found: {source}")
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"Unable to read manifest {source}: {exc}") from exc
    if not isinstance(data, dict):
        raise StorageError(f"Manifest must be a JSON object: {source}")
    try:
        return DatasetManifest(**data)
    except TypeError as exc:
        raise StorageError(f"Invalid manifest fields in {source}: {exc}") from exc


@dataclass(frozen=True)
class SnapshotMetadata:
    """Versioned provenance metadata stored separately from domain/snapshot."""

    metadata_version: str
    snapshot_id: str
    graph_id: str
    as_of: str
    dataset_id: str
    dataset_version: str
    manifest_sha256: str
    manifest_path: str | None
    record_count: int
    excluded_future_count: int
    transaction_artifact_path: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PointInTimeSnapshot:
    """Canonical domain/snapshot paired with its separate metadata and records."""

    snapshot: dict[str, str]
    metadata: SnapshotMetadata
    transactions: tuple[dict[str, Any], ...]


def derive_snapshot_id(
    *,
    graph_id: str,
    as_of: str,
    manifest: DatasetManifest,
    included_transactions: Sequence[dict[str, Any]],
) -> str:
    """Derive a deterministic snapshot_id from stable inputs and cutoff.

    Identity scheme:
      "snap-" + first 16 uppercase hex chars of SHA-256 over canonical JSON
      (sorted keys, compact separators) containing graph_id, normalized as_of
      UTC string, manifest content SHA-256, and the complete ordered list of
      canonical transaction records.
    """
    payload = {
        "graph_id": graph_id,
        "as_of": as_of,
        "manifest_sha256": manifest.content_sha256(),
        "transactions": [dict(tx) for tx in included_transactions],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256(encoded).hexdigest().upper()[:16]
    return f"snap-{digest}"


def create_point_in_time_snapshot(
    transactions: Sequence[dict[str, Any]],
    *,
    graph_id: str,
    as_of: str,
    manifest: DatasetManifest,
    manifest_path: str | None = None,
    transaction_artifact_path: str | None = None,
) -> PointInTimeSnapshot:
    """Create an in-memory immutable point-in-time snapshot up to UTC `as_of`.

    Includes only transactions with timestamp <= as_of. Preserves the canonical
    4-field domain/snapshot contract and puts provenance in SnapshotMetadata.
    """
    if not isinstance(graph_id, str) or len(graph_id) < 1:
        raise StorageError("graph_id must be a non-empty string")
    cutoff_dt = _parse_utc_z(as_of, "as_of")

    included: list[dict[str, Any]] = []
    excluded_future = 0
    for idx, tx in enumerate(transactions):
        res = validate_transaction(tx)
        if not res.is_valid:
            details = "; ".join(f"{e.field}: {e.reason}" for e in res.errors)
            raise StorageError(
                f"Cannot include invalid transaction at index {idx}: {details}"
            )
        tx_dt = _parse_utc_z(tx["timestamp"], "timestamp")
        if tx_dt <= cutoff_dt:
            included.append(dict(tx))
        else:
            excluded_future += 1

    snapshot_id = derive_snapshot_id(
        graph_id=graph_id,
        as_of=as_of,
        manifest=manifest,
        included_transactions=included,
    )
    canonical_snapshot = {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "snapshot_id": snapshot_id,
        "graph_id": graph_id,
        "as_of": as_of,
    }
    snap_check = validate_snapshot(canonical_snapshot)
    if not snap_check.is_valid:
        details = "; ".join(f"{e.field}: {e.reason}" for e in snap_check.errors)
        raise StorageError(f"Generated snapshot failed contract validation: {details}")

    metadata = SnapshotMetadata(
        metadata_version=SNAPSHOT_METADATA_VERSION,
        snapshot_id=snapshot_id,
        graph_id=graph_id,
        as_of=as_of,
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        manifest_sha256=manifest.content_sha256(),
        manifest_path=manifest_path,
        record_count=len(included),
        excluded_future_count=excluded_future,
        transaction_artifact_path=transaction_artifact_path,
    )
    return PointInTimeSnapshot(
        snapshot=canonical_snapshot,
        metadata=metadata,
        transactions=tuple(included),
    )


def create_snapshot_from_parquet(
    parquet_path: str | Path,
    *,
    graph_id: str,
    as_of: str,
    manifest: DatasetManifest,
    manifest_path: str | None = None,
) -> PointInTimeSnapshot:
    """Create a point-in-time snapshot from canonical transactions stored in Parquet."""
    records, _ = read_transactions_parquet(parquet_path)
    return create_point_in_time_snapshot(
        records,
        graph_id=graph_id,
        as_of=as_of,
        manifest=manifest,
        manifest_path=manifest_path,
        transaction_artifact_path=str(parquet_path),
    )


def persist_snapshot(
    pit_snapshot: PointInTimeSnapshot,
    snapshots_root: str | Path,
    *,
    write_transactions_parquet_file: bool = True,
) -> Path:
    """Persist a snapshot immutably under snapshots_root/<snapshot_id>/.

    Never overwrites an existing snapshot directory. Uses write_transactions_parquet
    for canonical transaction output.
    """
    snapshot_dir = Path(snapshots_root) / pit_snapshot.snapshot["snapshot_id"]
    if snapshot_dir.exists():
        raise SnapshotExistsError(
            f"Immutable snapshot already exists at {snapshot_dir}"
        )

    snapshot_dir.mkdir(parents=True, exist_ok=False)
    _atomic_write_json(pit_snapshot.snapshot, snapshot_dir / "snapshot.json", overwrite=False)
    _atomic_write_json(
        pit_snapshot.metadata.to_dict(), snapshot_dir / "metadata.json", overwrite=False
    )
    if write_transactions_parquet_file:
        write_transactions_parquet(
            pit_snapshot.transactions,
            snapshot_dir / "transactions.parquet",
            overwrite=False,
        )
    return snapshot_dir
