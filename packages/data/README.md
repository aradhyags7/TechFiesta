# Data preparation (`stratum-data`)

Licensed source records and dataset mappings → validated, normalized, deduplicated canonical transaction batches (Parquet), versioned manifests, immutable point-in-time snapshots, leakage-safe account features (`ml/features` `1.0.0`), and quality reports.

Read [the local contract](CONTRACT.md) and [scope rules](AGENTS.md) before working here.

## Package Structure

| Subpackage | Module | Purpose |
|---|---|---|
| `stratum_data.ingestion` | `json_reader.py` | Read-only UTF-8 JSON array reader (`load_json_transactions`, `ingest_json_transactions`, `RawBatch`, `IngestionError`). |
| `stratum_data.validation` | `models.py`, `validators.py`, `quality.py` | Strict validators for `domain/transaction` and `domain/snapshot` `1.0.0` plus batch quality reporting (`validate_transaction`, `validate_snapshot`, `validate_transaction_batch`, `QualityReport`, `QuarantinedRecord`, `ValidationResult`, `ValidationErrorDetail`). |
| `stratum_data.preprocessing` | `normalizer.py`, `dedup_order.py` | Timezone-aware ISO-8601 → UTC `Z` normalization, `(dataset_id, transaction_id)` deduplication, conflict quarantine, and deterministic UTC ordering with tie-ambiguity tracking (`normalize_timestamp_to_utc`, `normalize_and_validate_transactions`, `deduplicate_and_order_transactions`). |
| `stratum_data.storage` | `parquet.py`, `manifest.py` | Explicit Arrow/Parquet canonical storage, SHA-256 hashing, versioned `DatasetManifest`, and immutable point-in-time snapshots (`build_transaction_arrow_schema`, `write_transactions_parquet`, `read_transactions_parquet`, `compute_file_sha256`, `build_dataset_manifest`, `write_manifest`, `read_manifest`, `derive_snapshot_id`, `create_point_in_time_snapshot`, `create_snapshot_from_parquet`, `persist_snapshot`, `SnapshotExistsError`). |
| `stratum_data.features` | `preparation.py` | Leakage-safe account feature preparation (`prepare_account_features`, `validate_feature_record`, `FEATURE_NAMES`, `FeatureProvenance`, `FeaturePreparationResult`, `FeaturePreparationError`). |
| `stratum_data.pipelines` | `end_to_end.py` | Reproducible end-to-end orchestration with idempotent repeat reuse and partial-failure recovery (`run_data_pipeline`, `PipelineConfig`, `PipelineResult`, `PipelineError`, `PIPELINE_VERSION`). |

## End-to-End Pipeline Stages

`run_data_pipeline(PipelineConfig(...))` executes:

1. **Ingestion:** Read raw JSON transactions without modifying the source file and compute `source_sha256`.
2. **Normalization & Validation:** Convert timezone-aware timestamps to UTC `Z` and validate against `domain/transaction` `1.0.0`, preserving invalid records and original source indexes in `QualityReport`.
3. **Deduplication & Ordering:** Deduplicate on `(dataset_id, transaction_id)` (retain first exact duplicate; quarantine all conflicting occurrences), sort by UTC instant then original source index, and flag tied timestamps as ambiguous.
4. **Storage:** Atomically write retained canonical records to Parquet (`transactions.parquet`) and compute `artifact_sha256`.
5. **Manifest:** Write versioned `manifest.json` (`1.0.0`) with source/artifact hashes, schema version, record count, and sorted `input_versions`.
6. **Snapshot:** Build and immutably persist `snapshots/<snapshot_id>/` (`snapshot.json`, `metadata.json`, `transactions.parquet`) for `timestamp <= as_of`.
7. **Features:** Prepare deterministic `ml/features` `1.0.0` records and separate `FeatureProvenance`, enforcing cutoff, decision-time, dataset/manifest consistency, label separation, and single-currency safety.
8. **Completion Marker:** Atomically write `run_complete.json` only after every stage succeeds.

Repeat runs with identical inputs and config safely verify and reuse completed artifacts and immutable snapshots without overwriting. Partial failures remove only newly created outputs so retries succeed cleanly.

## Dependencies

Declared in [pyproject.toml](pyproject.toml):

- Python `>=3.11`
- Runtime: `pyarrow>=15.0` (imported lazily for Parquet operations)
- Optional dev: `pytest>=8.0`

## Running Tests

```bash
python -m unittest discover -s packages/data/tests -v
```
