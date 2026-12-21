# AMLSim point-in-time benchmark inputs

This step consumes the [canonical AMLSim extract](amlsim-benchmark-extract.md), the [eight-cutoff split plan and label sidecar](amlsim-benchmark-labels.md), and the versioned `account-features-v1` registry. All 24,086 accounts enter each snapshot. Transactions enter the directed graph only through the selected feature cutoff. Parallel transfers are retained and original transaction IDs point back to the canonical ledger.

The source has day precision. The 24-hour and seven-day counts, amounts, and counterparty features use whole observed days ending at the planned cutoff. Both minute-based timing features stay missing because the source supplies no within-day times. Account age stays missing because the extract lacks individual opening dates. Missing values are JSON `null` in feature rows.

| Local artifact | Contents |
|---|---|
| `<snapshot_id>/features.jsonl` | One record per sorted account ID. Each `values` vector follows `feature_names` in the input manifest. Row position is the zero-based graph node index. These are internal feature rows supporting missing values. |
| `<snapshot_id>/edges.csv.gz` | Directed `(source_index, destination_index, transaction_id)` rows in snapshot transfer order. Restore amounts and timestamps through the hashed `transactions.jsonl` source. The reverse GraphSAGE relation swaps the two index columns. |
| `manifest.json` | Source hashes, per-snapshot cutoff, split, account and edge counts, feature order, output file hashes, and actual split coverage. |

The exporter checks six feature totals per snapshot against daily source counts and amounts. A future-transfer probe checks that adding a transfer after each cutoff leaves the earlier features and graph unchanged. For every exported edge it checks time and endpoint alignment. The exporter reads the account labels after building the input artifacts, checks that they arrive after the feature cutoff and before the cohort freeze, and verifies that the standard splitter reproduces the planned counts. The generated model input files contain observed features and edges. Training passes the separate label sidecar to the splitter.

## Generate locally

From the repository root:

```powershell
$env:PYTHONPATH = 'packages/ml/src'
$root = Join-Path $env:LOCALAPPDATA 'STRATUM/benchmarks'
python -B packages/ml/tools/amlsim_inputs.py `
  (Join-Path $root 'amlsim-24k-v1') `
  (Join-Path $root 'amlsim-24k-labels-v1') `
  (Join-Path $root 'amlsim-24k-inputs-v1')
```

Choose a new output directory outside the repository. Keep the extract and the input manifest together so every edge remains traceable. The [benchmark runner](amlsim-benchmark-run.md) consumes these inputs for the model comparison.
