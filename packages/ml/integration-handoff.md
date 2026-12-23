# Phase 1 worker and React handoff

The exporter produces a local JSON file with two examples. `worker` shows actual GraphSAGE and Leiden outputs on the chronological fixture (`synthetic-l2`). `react` shows case `case-weekly-early` from the weekly replay (`weekly-early`), whose historical candidate records are supplied by the fixture. Each example carries its own dataset context. The outer JSON layout is for the fixture. The individual records use the existing v1 schemas.

## Worker inputs and output records

1. Resolve the job's dataset and snapshot to a historical transfer graph and its matching account features. Pass the fitted GraphSAGE model and `AccountGraph` to [`prepare_worker_handoff`](src/stratum_ml/inference/handoff.py). Carry the job ID, dataset ID, snapshot ID, cutoff, currency, feature version, model version, and training-label cutoff with the result.
2. Persist `ml/inference-result`, `ml/risk-score`, `ml/embedding`, and `ml/candidate-ring`. `inference_result.score_ids` resolves to `risk_scores[].score_id`. The model version is shared across those model records. Join scores and embeddings by account within the enclosing dataset, snapshot, currency, and model version. The v1 embedding record requires that enclosing context to identify the observation. Preserve the candidate's original score.
3. For each candidate with a seed, use `RingSeedHints.as_afce_request` to form `engine/afce-request` with a run ID, observed transaction IDs, and a state budget. Join the request to the candidate by `(snapshot_id, ring_id)` and to `engine/afce-result` by `(snapshot_id, run_id)`. Keep any seedless candidate available for review. Resolve `allocation_ids` and `evidence_ids` in the result to `engine/flow-allocation` and `investigation/evidence` records. Their transaction IDs point to the original ledger rows. Pass the same witness to Spectra, Aegis, and the alert renderer when that witness is available.
4. The worker owns retry deduplication by job ID, durable storage before success publication, and publishing versioned result references. The example exercises the ML and native handoff boundaries. See the [worker contract](../../apps/worker/CONTRACT.md) and [ML-to-engine interface](../../contracts/interfaces/ml-to-engine.md).

## React views and join keys

Use `case.case_id` as the investigation key and the selected snapshot and ring IDs as the current view selection. Keep account and ring lookups within the case's dataset. Treat missing records as unavailable and preserve the original scores and integer amounts.

| View | Records and joins |
|---|---|
| Ring | Resolve the selected `(snapshot_id, ring_id)` in `candidates` (`ml/candidate-ring`). Join `roles` (`intelligence/account-role`) by `(snapshot_id, ring_id, account_id)`. Resolve each `assessments` record (`intelligence/bystander-assessment`) by `(run_id, account_id)` through the AFCE request for the selected ring. Its `evidence_ids` resolve to `afce_evidence`; `transaction_ids` there resolve to `observed_transfers`. Join the explanation by `case_id` and display its text as plain text. The fixture has roles and assessments for the selected ring. The peer and earlier snapshots exercise missing review data. |
| Operation | Resolve `operation.ring_ids` and each `operation_links` endpoint against `candidates` at the operation's snapshot. The operation and link records require the enclosing snapshot context. The sample link's `evidence_ids` resolve to the verified contact associations. The associations are fixture-side Nexus inputs. Resolve these references from the backend evidence source when wiring the live view. |
| Timeline | Use `timeline.snapshot_ids` in order for the weekly slider. Each ID resolves to a `domain/snapshot` in `snapshots` for the cutoff, and `lineage_ring_ids[snapshot_id]` resolves to that week's `ml/candidate-ring`. Join `emergence.ring_id` to the timeline's anchor `ring_id`. Display `estimated_at` as the estimated first shifted cutoff and `detected_at` as the recorded detection time. The anchor and currently selected candidate can have different ring IDs. |

`case.evidence_ids` and `explanation.evidence_ids` resolve to two sources in this case. Native attribution references resolve to `afce_evidence`, and link references resolve to `identifier_associations`. Keep the source when displaying evidence. `lineage_ring_ids` and the selected IDs are fixture context for lookup rather than extra fields on the closed v1 records.

### Approve and Clear

Both actions target the case, using the same `case_id` in the URL and `investigation/feedback` body. The planned route is `POST /api/v1/cases/{case_id}/feedback`, returning `investigation/audit-event`. The exporter gives separate example bodies for **Approve** and **Clear**. The `approve` and `clear` decision strings and `open` case status are fixture values. The schema currently allows strings, so the API owner must settle the vocabulary and status transitions before live wiring. The payload includes a reviewer ID and UTC review time. The exporter validates examples locally and makes no API calls. [Planned API boundary](../../contracts/api/README.md)

## Generate the checked example

Use the [Phase 1 validation environment](README.md#phase-1-synthetic-validation) with the native CLI from `fdfd14e` and the intelligence source from `21ca42c`. This export uses the two checked-in synthetic fixtures.

```powershell
$env:PYTHONPATH = 'packages/ml/src;' + (Join-Path $intelligenceCheckout 'packages/intelligence/src')
$env:OMP_NUM_THREADS = '1'
$output = Join-Path $env:TEMP ('techfiesta-worker-react-' + [guid]::NewGuid() + '.json')
python -B packages/ml/tests/export_integration_handoff.py 'C:/path/to/engine/crates/target/debug/stratum-cli.exe' $output
```

The exporter checks two worker snapshots through native AFCE, then validates the React records and ID references across the ring, operation, and timeline views before writing the file. Keep the generated output outside Git.
