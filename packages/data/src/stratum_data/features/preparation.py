"""Leakage-safe account feature preparation aligned with ml/features 1.0.0.

Note on contract gap:
  contracts/schemas/v1/ml/features.schema.json defines only the envelope
  (schema_version, account_id, as_of, values) without naming specific features.
  This module computes minimal, deterministic structural aggregates strictly
  from canonical domain/transaction fields and records feature_names order
  in separate FeatureProvenance metadata. Coordinate final ML feature
  definitions with packages/ml/ via contracts/ in a separate review.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
import math
from typing import Any, Sequence

from stratum_data.storage import DatasetManifest, PointInTimeSnapshot
from stratum_data.validation import validate_snapshot, validate_transaction

FEATURE_SCHEMA_TITLE = "ml/features"
FEATURE_SCHEMA_VERSION = "1.0.0"

# Deterministic ordering of elements inside each ml/features.values array.
FEATURE_NAMES: tuple[str, ...] = (
    "incoming_tx_count",
    "outgoing_tx_count",
    "incoming_amount_minor",
    "outgoing_amount_minor",
    "unique_in_counterparties",
    "unique_out_counterparties",
)

_FORBIDDEN_LABEL_KEYS = frozenset(
    {
        "label",
        "labels",
        "is_mule",
        "is_fraud",
        "target",
        "ground_truth",
        "ring_label",
        "y",
    }
)


class FeaturePreparationError(Exception):
    """Raised when feature preparation violates leakage or consistency rules."""


@dataclass(frozen=True)
class FeatureProvenance:
    """Provenance metadata stored separately from canonical ml/features payloads."""

    dataset_id: str
    dataset_version: str
    mapping_id: str
    mapping_version: str
    snapshot_id: str
    graph_id: str
    as_of: str
    feature_schema_title: str
    feature_schema_version: str
    feature_names: tuple[str, ...]
    manifest_sha256: str
    input_artifact_path: str | None
    transaction_count: int
    account_count: int


@dataclass(frozen=True)
class FeaturePreparationResult:
    """Canonical ml/features records paired with separate provenance metadata."""

    features: tuple[dict[str, Any], ...]
    provenance: FeatureProvenance


def _parse_utc_z(value: Any, field_name: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise FeaturePreparationError(
            f"{field_name} must be a UTC ISO-8601 string ending in 'Z'"
        )
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise FeaturePreparationError(
            f"{field_name} is not a valid ISO-8601 date-time"
        ) from exc


def validate_feature_record(record: dict[str, Any]) -> None:
    """Validate a single record against contracts/schemas/v1/ml/features.schema.json."""
    required = {"schema_version", "account_id", "as_of", "values"}
    if set(record.keys()) != required:
        raise FeaturePreparationError(
            f"ml/features record keys must be exactly {sorted(required)}"
        )
    if record["schema_version"] != FEATURE_SCHEMA_VERSION:
        raise FeaturePreparationError(
            f"schema_version must equal '{FEATURE_SCHEMA_VERSION}'"
        )
    if not isinstance(record["account_id"], str) or len(record["account_id"]) < 1:
        raise FeaturePreparationError("account_id must be a non-empty string")
    _parse_utc_z(record["as_of"], "as_of")
    values = record["values"]
    if not isinstance(values, list) or len(values) < 1:
        raise FeaturePreparationError("values must be a non-empty array of numbers")
    for idx, val in enumerate(values):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            raise FeaturePreparationError(
                f"values[{idx}] must be a finite number"
            )


def _check_snapshot_and_manifest_consistency(
    pit_snapshot: PointInTimeSnapshot,
    manifest: DatasetManifest,
    as_of: str,
) -> None:
    snap_check = validate_snapshot(pit_snapshot.snapshot)
    if not snap_check.is_valid:
        details = "; ".join(f"{e.field}: {e.reason}" for e in snap_check.errors)
        raise FeaturePreparationError(f"Invalid snapshot contract: {details}")

    meta = pit_snapshot.metadata
    if pit_snapshot.snapshot["snapshot_id"] != meta.snapshot_id:
        raise FeaturePreparationError("Snapshot ID mismatch between snapshot and metadata")
    if pit_snapshot.snapshot["as_of"] != as_of or meta.as_of != as_of:
        raise FeaturePreparationError(
            f"Cutoff mismatch: expected as_of={as_of!r}, "
            f"got snapshot={pit_snapshot.snapshot['as_of']!r}, metadata={meta.as_of!r}"
        )
    if manifest.dataset_id != meta.dataset_id:
        raise FeaturePreparationError(
            f"Dataset ID mismatch: manifest={manifest.dataset_id!r}, "
            f"snapshot={meta.dataset_id!r}"
        )
    if manifest.dataset_version != meta.dataset_version:
        raise FeaturePreparationError(
            f"Dataset version mismatch: manifest={manifest.dataset_version!r}, "
            f"snapshot={meta.dataset_version!r}"
        )
    if manifest.content_sha256() != meta.manifest_sha256:
        raise FeaturePreparationError(
            "Manifest content SHA-256 does not match snapshot metadata provenance"
        )


def prepare_account_features(
    pit_snapshot: PointInTimeSnapshot,
    manifest: DatasetManifest,
    *,
    as_of: str,
    decision_time: str | None = None,
    transactions_override: Sequence[dict[str, Any]] | None = None,
) -> FeaturePreparationResult:
    """Compute deterministic, leakage-safe ml/features from an immutable snapshot.

    Rejects:
    - Non-UTC or invalid as_of / decision_time / transaction timestamps.
    - Future-dated transactions (timestamp > as_of).
    - Snapshot cutoff after decision_time (as_of > decision_time).
    - Mismatched dataset IDs, dataset versions, snapshot IDs, or manifest hashes.
    - Any label/ground-truth keys present in input records.
    """
    cutoff_dt = _parse_utc_z(as_of, "as_of")
    if decision_time is not None:
        decision_dt = _parse_utc_z(decision_time, "decision_time")
        if cutoff_dt > decision_dt:
            raise FeaturePreparationError(
                f"Feature cutoff as_of ({as_of}) exceeds decision_time ({decision_time})"
            )

    _check_snapshot_and_manifest_consistency(pit_snapshot, manifest, as_of)

    source_transactions = (
        transactions_override
        if transactions_override is not None
        else pit_snapshot.transactions
    )

    in_count: dict[str, int] = defaultdict(int)
    out_count: dict[str, int] = defaultdict(int)
    in_amount: dict[str, int] = defaultdict(int)
    out_amount: dict[str, int] = defaultdict(int)
    in_counterparties: dict[str, set[str]] = defaultdict(set)
    out_counterparties: dict[str, set[str]] = defaultdict(set)
    accounts: set[str] = set()
    currencies_seen: set[str] = set()

    for idx, tx in enumerate(source_transactions):
        if isinstance(tx, dict):
            leaked_labels = sorted(_FORBIDDEN_LABEL_KEYS & set(tx.keys()))
            if leaked_labels:
                raise FeaturePreparationError(
                    f"Label/ground-truth fields forbidden in feature input at index {idx}: {leaked_labels}"
                )

        res = validate_transaction(tx)
        if not res.is_valid:
            details = "; ".join(f"{e.field}: {e.reason}" for e in res.errors)
            raise FeaturePreparationError(
                f"Invalid transaction at index {idx}: {details}"
            )

        if tx["dataset_id"] != manifest.dataset_id:
            raise FeaturePreparationError(
                f"Transaction dataset_id mismatch at index {idx}: "
                f"expected {manifest.dataset_id!r}, got {tx['dataset_id']!r}"
            )

        tx_dt = _parse_utc_z(tx["timestamp"], f"transactions[{idx}].timestamp")
        if tx_dt > cutoff_dt:
            raise FeaturePreparationError(
                f"Future-dated transaction rejected at index {idx}: "
                f"{tx['timestamp']} > as_of {as_of}"
            )

        currency = tx["currency"]
        currencies_seen.add(currency)
        if len(currencies_seen) > 1:
            raise FeaturePreparationError(
                f"Mixed currencies detected in feature input: {sorted(currencies_seen)}. "
                "Cross-currency amount_minor aggregation is forbidden; "
                "coordinate a per-currency feature schema via contracts/."
            )

        src = tx["source_account_id"]
        dst = tx["destination_account_id"]
        amt = tx["amount_minor"]

        accounts.add(src)
        accounts.add(dst)
        out_count[src] += 1
        out_amount[src] += amt
        out_counterparties[src].add(dst)
        in_count[dst] += 1
        in_amount[dst] += amt
        in_counterparties[dst].add(src)

    feature_records: list[dict[str, Any]] = []
    for account_id in sorted(accounts):
        record = {
            "schema_version": FEATURE_SCHEMA_VERSION,
            "account_id": account_id,
            "as_of": as_of,
            "values": [
                in_count[account_id],
                out_count[account_id],
                in_amount[account_id],
                out_amount[account_id],
                len(in_counterparties[account_id]),
                len(out_counterparties[account_id]),
            ],
        }
        validate_feature_record(record)
        feature_records.append(record)

    provenance = FeatureProvenance(
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        mapping_id=manifest.mapping_id,
        mapping_version=manifest.mapping_version,
        snapshot_id=pit_snapshot.snapshot["snapshot_id"],
        graph_id=pit_snapshot.snapshot["graph_id"],
        as_of=as_of,
        feature_schema_title=FEATURE_SCHEMA_TITLE,
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        feature_names=FEATURE_NAMES,
        manifest_sha256=manifest.content_sha256(),
        input_artifact_path=pit_snapshot.metadata.transaction_artifact_path,
        transaction_count=len(source_transactions),
        account_count=len(feature_records),
    )
    return FeaturePreparationResult(
        features=tuple(feature_records),
        provenance=provenance,
    )
