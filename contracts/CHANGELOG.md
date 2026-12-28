# Contract history

## 1.1.0 proposal for Genome and Aegis (H-011, H-014)

- `intelligence/fingerprint` adds optional descriptor metadata with nullable raw measurements, plus optional `dataset_id`, `run_id`, `currency`, `budget_exhausted`, and `as_of`.
- `intelligence/bystander-assessment` adds optional `outlook`, `reasons`, and `uncertainties`, enumerates the producer's indicator codes, and defines `exposure_minor`.
- The `1.0.0` schemas stay available. Serving `1.1.0` requires coordination between the producer and consumers.

## 1.0.0 draft

Initial proposed wire schemas and synthetic examples. No runtime compatibility claims.

## H-018 — Optional Lineage Fields & Risk Score Lookup Status (v1)

- Added optional `dataset_id`, `run_id`, `currency` to `ml/candidate-ring` (`snapshot_id` remains required).
- Added optional `dataset_id`, `currency`, `evidence_source` (`afce_evidence` | `identifier_associations`) to `investigation/evidence` (`run_id` remains required).
- Added optional `link_id`, `dataset_id`, `snapshot_id`, `run_id` to `intelligence/network-link`.
- Added optional `dataset_id`, `snapshot_id`, `run_id` to `intelligence/operation`.
- Added `ml/risk-score-status.schema.json` (`present` | `missing` lookup wrapper); `ml/risk-score.schema.json` remains unchanged.
- `investigation/case.status` remains unconstrained pending team agreement.
