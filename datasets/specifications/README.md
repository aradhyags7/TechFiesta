# Dataset Specifications

Reviewed dataset specifications live here. Each specification documents provenance required by [datasets/README.md](../README.md):

- `dataset_id` and `dataset_version`
- Source artifact path and SHA-256 hash
- Target canonical schema (`contracts/schemas/v1/domain/transaction.schema.json`)
- `label_granularity` and `split_dates`
- Deduplication, ordering, currency, amount, missing-counterparty, and ambiguous-mapping policies

## Current Specifications

- [synthetic-01.spec.json](synthetic-01.spec.json) — Minimal fixture (`contracts/fixtures/minimal/transactions.json`).
