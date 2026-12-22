# GraphSAGE validation and class weighting

The training split has 320 positive account-snapshot outcomes and 51,790 negatives. The original loss gives each row equal weight. This comparison uses the same training graphs, features, architecture, optimizer settings, epochs, and seed while changing the weight assigned to each positive example. The trainer divides the summed loss by the total example weight to keep the loss scale consistent across settings.

| Candidate | Positive weight |
|---|---|
| Unweighted | `1` |
| Moderate | Square root of the training negative-to-positive ratio |
| Balanced | Training negative-to-positive ratio |

The first comparison uses cumulative message history. After checking whether class weighting alone improves the top 100, the runner also compares the moderate and balanced weights using the last 7, 14 and 28 days of messages. Each window applies to both incoming and outgoing edges during training and scoring. The accounts, node features and labels use the same frozen inputs in every variant.

The runner scores each candidate on the two validation snapshots. It uses validation average precision as the selection metric, precision at the fixed review budget as the tie breaker, and the listed order if both metrics tie. It also fits LightGBM on the same training records for a validation reference. First positive rank, the top-100 score threshold, and positive and negative score summaries help distinguish weak ranking from a chosen probability threshold. The review uses the same eligible observations and sorting rules as the original report.

The report includes the loss of a constant prediction at the training prevalence for comparison with the unweighted GraphSAGE loss. Weighted scores are suitable for comparing ranks. Treat probability calibration as a separate question. The test split stays out of this experiment.

## Run locally

Use the same environment as the [24K benchmark](amlsim-benchmark-run.md). From the repository root:

```powershell
$env:PYTHONPATH = 'packages/ml/src'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$root = Join-Path $env:LOCALAPPDATA 'STRATUM/benchmarks'
python -B packages/ml/tools/amlsim_graphsage_validation.py `
  (Join-Path $root 'amlsim-24k-v1') `
  (Join-Path $root 'amlsim-24k-labels-v1') `
  (Join-Path $root 'amlsim-24k-inputs-v1') `
  (Join-Path $root ('amlsim-24k-graphsage-validation-' + [guid]::NewGuid() + '.json')) --review-budget 100
```

Choose a new output file outside the repository. The report includes the frozen input hashes, exact candidate settings, ranking diagnostics, and selected GraphSAGE configuration. The benchmark runner accepts it through `--graphsage-selection` and verifies the input hashes and review budget before applying that configuration.

## Top-100 follow-up

The earlier selection optimized average precision across the whole validation ranking. This follow-up prioritizes the number of confirmed positives in the first 100 eligible observations, with average precision as the tie-breaker. It compares the moderate and balanced seven-day configurations at 40 and 80 epochs, plus LightGBM and three blends for each GraphSAGE configuration. Each blend averages score percentiles across the complete scored validation population, using 10%, 25%, or 50% GraphSAGE weight. Equal model scores receive the same percentile, and labels enter only when evaluating the resulting ranking.

```powershell
python -B packages/ml/tools/amlsim_top100_validation.py `
  (Join-Path $root 'amlsim-24k-v1') `
  (Join-Path $root 'amlsim-24k-labels-v1') `
  (Join-Path $root 'amlsim-24k-inputs-v1') `
  (Join-Path $root 'amlsim-24k-graphsage-validation.json') `
  (Join-Path $root 'amlsim-24k-top100-validation.json')
```

This report identifies the best standalone GraphSAGE and the best overall ranking on validation. Since these same two snapshots guide selection and measure performance, their results are exploratory. The earlier test report provides context. This command does not score test snapshots.
