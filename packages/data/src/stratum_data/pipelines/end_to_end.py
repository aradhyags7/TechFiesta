"""Reproducible end-to-end STRATUM data preparation pipeline with safe repeat & recovery."""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any

from stratum_data.features import (
    FeaturePreparationResult,
    prepare_account_features,
)
from stratum_data.ingestion import load_json_transactions
from stratum_data.preprocessing import (
    DeduplicationAndOrderResult,
    deduplicate_and_order_transactions,
    normalize_and_validate_transactions,
)
from stratum_data.storage import (
    DatasetManifest,
    ParquetWriteResult,
    PointInTimeSnapshot,
    SnapshotExistsError,
    build_dataset_manifest,
    compute_file_sha256,
    create_snapshot_from_parquet,
    persist_snapshot,
    read_manifest,
    read_transactions_parquet,
    write_manifest,
    write_transactions_parquet,
)
from stratum_data.validation import QualityReport

PIPELINE_VERSION = "1.0.0"
COMPLETION_MARKER_VERSION = "1.0.0"


class PipelineError(Exception):
    """Raised when a pipeline stage fails, preserving the stage name."""

    def __init__(self, stage: str, message: str) -> None:
        self.stage = stage
        super().__init__(f"[{stage}] {message}")


@dataclass(frozen=True)
class PipelineConfig:
    """Explicit configuration for a reproducible end-to-end pipeline run."""

    source_path: Path
    output_dir: Path
    dataset_id: str
    dataset_version: str
    mapping_id: str
    mapping_version: str
    graph_id: str
    as_of: str
    decision_time: str | None = None
    overwrite_artifacts: bool = False
    input_versions: dict[str, str] = field(default_factory=dict)

    @property
    def parquet_path(self) -> Path:
        return self.output_dir / "transactions.parquet"

    @property
    def manifest_path(self) -> Path:
        return self.output_dir / "manifest.json"

    @property
    def completion_marker_path(self) -> Path:
        return self.output_dir / "run_complete.json"

    @property
    def snapshots_dir(self) -> Path:
        return self.output_dir / "snapshots"


@dataclass(frozen=True)
class PipelineResult:
    """Structured outcome of an end-to-end pipeline execution."""

    config: PipelineConfig
    parquet_result: ParquetWriteResult
    manifest: DatasetManifest
    manifest_path: Path
    snapshot: PointInTimeSnapshot
    snapshot_dir: Path
    features: FeaturePreparationResult
    quality_report: QualityReport
    dedup_result: DeduplicationAndOrderResult
    source_sha256: str
    artifact_sha256: str
    counts: dict[str, int]
    artifacts_reused: bool = False
    snapshot_reused: bool = False


def _atomic_write_json(payload: dict[str, Any], target: Path) -> None:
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
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _verify_existing_snapshot(
    snapshot_dir: Path, expected: PointInTimeSnapshot
) -> None:
    snap_path = snapshot_dir / "snapshot.json"
    meta_path = snapshot_dir / "metadata.json"
    tx_path = snapshot_dir / "transactions.parquet"

    if not snap_path.is_file() or not meta_path.is_file() or not tx_path.is_file():
        raise PipelineError(
            "snapshot",
            f"Existing snapshot directory is incomplete: {snapshot_dir}",
        )

    actual_snap = json.loads(snap_path.read_text(encoding="utf-8"))
    if actual_snap != expected.snapshot:
        raise PipelineError(
            "snapshot",
            f"Existing snapshot.json does not match expected canonical snapshot at {snapshot_dir}",
        )

    actual_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if actual_meta != expected.metadata.to_dict():
        raise PipelineError(
            "snapshot",
            f"Existing snapshot metadata provenance mismatch at {snapshot_dir}",
        )

    actual_txs, _ = read_transactions_parquet(tx_path)
    if actual_txs != list(expected.transactions):
        raise PipelineError(
            "snapshot",
            f"Existing snapshot transactions do not match expected records at {snapshot_dir}",
        )


def _try_reuse_existing_artifacts(
    config: PipelineConfig,
    *,
    source_sha256: str,
    expected_records: list[dict[str, Any]],
) -> tuple[ParquetWriteResult, DatasetManifest, str] | None:
    """Return existing (parquet_result, manifest, artifact_sha256) if identical run completed."""
    marker_path = config.completion_marker_path
    if not config.parquet_path.exists() and not config.manifest_path.exists():
        return None

    if not marker_path.is_file():
        if config.overwrite_artifacts:
            return None
        raise PipelineError(
            "storage",
            f"Incomplete prior artifacts found in {config.output_dir} without "
            f"{marker_path.name}. Refusing to reuse or overwrite.",
        )

    if not config.parquet_path.is_file() or not config.manifest_path.is_file():
        raise PipelineError(
            "storage",
            f"Completion marker exists in {config.output_dir} but required artifacts are missing.",
        )

    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    existing_manifest = read_manifest(config.manifest_path)
    existing_records, parquet_meta = read_transactions_parquet(config.parquet_path)
    existing_artifact_sha = compute_file_sha256(config.parquet_path)

    merged_versions = {"pipeline": PIPELINE_VERSION, **config.input_versions}
    matches_run = (
        marker.get("source_sha256") == source_sha256
        and marker.get("artifact_sha256") == existing_artifact_sha
        and marker.get("manifest_sha256") == existing_manifest.content_sha256()
        and marker.get("as_of") == config.as_of
        and marker.get("graph_id") == config.graph_id
        and existing_manifest.dataset_id == config.dataset_id
        and existing_manifest.dataset_version == config.dataset_version
        and existing_manifest.mapping_id == config.mapping_id
        and existing_manifest.mapping_version == config.mapping_version
        and existing_manifest.source_sha256 == source_sha256
        and existing_manifest.artifact_sha256 == existing_artifact_sha
        and existing_manifest.input_versions == dict(sorted(merged_versions.items()))
        and existing_records == expected_records
    )
    if not matches_run:
        if config.overwrite_artifacts:
            return None
        raise PipelineError(
            "storage",
            f"Existing completed artifacts in {config.output_dir} do not match the "
            "current input data, manifest, or cutoff. Refusing to overwrite.",
        )

    return parquet_meta, existing_manifest, existing_artifact_sha


def _cleanup_created_paths(
    created_files: list[Path], created_dirs: list[Path]
) -> None:
    """Remove only files/directories created during a failed attempt."""
    for file_path in reversed(created_files):
        if file_path.exists():
            file_path.unlink(missing_ok=True)
    for dir_path in reversed(created_dirs):
        if dir_path.exists():
            shutil.rmtree(dir_path, ignore_errors=True)


def run_data_pipeline(config: PipelineConfig) -> PipelineResult:
    """Execute the full STRATUM data pipeline with safe repeat & failure recovery.

    - Identical repeated execution on a completed output_dir verifies and safely
      reuses existing Parquet, manifest, and immutable snapshot without overwriting.
    - Changed source data, cutoff, or mismatched existing snapshot metadata is rejected.
    - Partial failures after Parquet/manifest/snapshot creation clean up ONLY the
      newly created incomplete outputs so retries succeed without leaving corrupt runs.
    - A run_complete.json marker is written only after all stages succeed.
    """
    created_files: list[Path] = []
    created_dirs: list[Path] = []
    artifacts_reused = False
    snapshot_reused = False

    # 1. Ingestion
    try:
        raw_batch = load_json_transactions(config.source_path)
        source_sha256 = compute_file_sha256(config.source_path)
    except Exception as exc:
        raise PipelineError("ingestion", str(exc)) from exc

    # 2. Normalization and Validation
    try:
        norm_result = normalize_and_validate_transactions(raw_batch.records)
    except Exception as exc:
        raise PipelineError("normalization_and_validation", str(exc)) from exc

    invalid_indexes = {item.index for item in norm_result.quality_report.invalid_records}
    valid_source_indexes = [
        meta.index
        for meta in norm_result.normalized_records
        if meta.index not in invalid_indexes
    ]

    # 3. Deduplication and Deterministic Ordering
    try:
        dedup_result = deduplicate_and_order_transactions(
            norm_result.valid_records,
            source_indexes=valid_source_indexes,
        )
    except Exception as exc:
        raise PipelineError("deduplication_and_ordering", str(exc)) from exc

    # Check for safe identical repeat execution before writing anything.
    try:
        reused = _try_reuse_existing_artifacts(
            config,
            source_sha256=source_sha256,
            expected_records=dedup_result.ordered_records,
        )
    except PipelineError:
        raise
    except Exception as exc:
        raise PipelineError("storage", str(exc)) from exc

    if reused is not None:
        parquet_result, manifest, artifact_sha256 = reused
        manifest_path = config.manifest_path
        artifacts_reused = True
    else:
        # 4. Canonical Parquet Storage
        existed_parquet = config.parquet_path.exists()
        try:
            parquet_result = write_transactions_parquet(
                dedup_result.ordered_records,
                config.parquet_path,
                overwrite=config.overwrite_artifacts,
            )
            if not existed_parquet:
                created_files.append(config.parquet_path)
            artifact_sha256 = compute_file_sha256(config.parquet_path)
        except Exception as exc:
            _cleanup_created_paths(created_files, created_dirs)
            raise PipelineError("storage", str(exc)) from exc

        # 5. Versioned Dataset Manifest
        existed_manifest = config.manifest_path.exists()
        try:
            merged_versions = {"pipeline": PIPELINE_VERSION, **config.input_versions}
            manifest = build_dataset_manifest(
                dataset_id=config.dataset_id,
                dataset_version=config.dataset_version,
                mapping_id=config.mapping_id,
                mapping_version=config.mapping_version,
                source_path=str(config.source_path),
                source_sha256=source_sha256,
                artifact_path=str(config.parquet_path),
                artifact_sha256=artifact_sha256,
                record_count=parquet_result.record_count,
                input_versions=merged_versions,
            )
            manifest_path = write_manifest(
                manifest,
                config.manifest_path,
                overwrite=config.overwrite_artifacts,
            )
            if not existed_manifest:
                created_files.append(manifest_path)
        except Exception as exc:
            _cleanup_created_paths(created_files, created_dirs)
            raise PipelineError("manifest", str(exc)) from exc

    # 6. Immutable Point-in-Time Snapshot (reuse only on exact match; never overwrite)
    try:
        pit_snapshot = create_snapshot_from_parquet(
            config.parquet_path,
            graph_id=config.graph_id,
            as_of=config.as_of,
            manifest=manifest,
            manifest_path=str(manifest_path),
        )
        snapshot_dir = config.snapshots_dir / pit_snapshot.snapshot["snapshot_id"]
        if snapshot_dir.exists():
            _verify_existing_snapshot(snapshot_dir, pit_snapshot)
            snapshot_reused = True
        else:
            try:
                snapshot_dir = persist_snapshot(
                    pit_snapshot,
                    config.snapshots_dir,
                    write_transactions_parquet_file=True,
                )
                created_dirs.append(snapshot_dir)
            except SnapshotExistsError as exc:
                raise PipelineError("snapshot", str(exc)) from exc
    except PipelineError:
        _cleanup_created_paths(created_files, created_dirs)
        raise
    except Exception as exc:
        _cleanup_created_paths(created_files, created_dirs)
        raise PipelineError("snapshot", str(exc)) from exc

    # 7. Leakage-Safe Account Features
    try:
        feature_result = prepare_account_features(
            pit_snapshot,
            manifest,
            as_of=config.as_of,
            decision_time=config.decision_time,
        )
    except Exception as exc:
        _cleanup_created_paths(created_files, created_dirs)
        raise PipelineError("features", str(exc)) from exc

    # 8. Write completion marker only after every stage has succeeded.
    if not artifacts_reused or not config.completion_marker_path.is_file():
        marker_payload = {
            "completion_marker_version": COMPLETION_MARKER_VERSION,
            "pipeline_version": PIPELINE_VERSION,
            "source_sha256": source_sha256,
            "artifact_sha256": artifact_sha256,
            "manifest_sha256": manifest.content_sha256(),
            "snapshot_id": pit_snapshot.snapshot["snapshot_id"],
            "graph_id": config.graph_id,
            "as_of": config.as_of,
        }
        try:
            _atomic_write_json(marker_payload, config.completion_marker_path)
        except Exception as exc:
            _cleanup_created_paths(created_files, created_dirs)
            raise PipelineError("completion", str(exc)) from exc

    counts: dict[str, int] = {
        "raw_total": len(raw_batch.records),
        "valid_after_norm_and_validation": norm_result.quality_report.valid_count,
        "invalid_quarantined": norm_result.quality_report.invalid_count,
        "duplicate_suppressed": dedup_result.duplicate_count,
        "conflict_quarantined": dedup_result.conflict_record_count,
        "retained_canonical": dedup_result.retained_count,
        "snapshot_included": pit_snapshot.metadata.record_count,
        "snapshot_excluded_future": pit_snapshot.metadata.excluded_future_count,
        "feature_accounts": feature_result.provenance.account_count,
    }

    return PipelineResult(
        config=config,
        parquet_result=parquet_result,
        manifest=manifest,
        manifest_path=manifest_path,
        snapshot=pit_snapshot,
        snapshot_dir=snapshot_dir,
        features=feature_result,
        quality_report=norm_result.quality_report,
        dedup_result=dedup_result,
        source_sha256=source_sha256,
        artifact_sha256=artifact_sha256,
        counts=counts,
        artifacts_reused=artifacts_reused,
        snapshot_reused=snapshot_reused,
    )
