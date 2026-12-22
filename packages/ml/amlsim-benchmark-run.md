# AMLSim 24K account benchmark

The runner consumes the hashed [AMLSim extract](amlsim-benchmark-extract.md), [account labels and split plan](amlsim-benchmark-labels.md), and [point-in-time inputs](amlsim-benchmark-inputs.md). It rechecks the manifest links, reads the frozen feature rows, and resolves every loaded graph edge against the visible ledger, preserving the transfer ID and direction. The split builder joins the labels after the input checks. Validation contributes to coverage. Both models use the same confirmed training and test rows.

The reference comparison uses the repository defaults. LightGBM runs up to 50 boosting rounds. The directed GraphSAGE model trains for 40 epochs with 16 hidden channels, 8 embedding dimensions, and seed 42. The review budget is set to 100 account-snapshot observations before scoring. The report records average precision, precision and recall at the review budget, label coverage, and GraphSAGE's training loss. Each model scores the entire test population, and the ranking metrics use confirmed outcomes. Interpret the review budget within that eligible population.

## Run locally

Use an environment with the dependencies from `requirements-lightgbm.txt` and `requirements-graphsage.txt`. From the repository root:

```powershell
$env:PYTHONPATH = 'packages/ml/src'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$root = Join-Path $env:LOCALAPPDATA 'STRATUM/benchmarks'
python -B packages/ml/tools/amlsim_benchmark.py `
  (Join-Path $root 'amlsim-24k-v1') `
  (Join-Path $root 'amlsim-24k-labels-v1') `
  (Join-Path $root 'amlsim-24k-inputs-v1') `
  (Join-Path $root 'amlsim-24k-benchmark-v1.json') --review-budget 100
```

Choose a new report filename outside the repository. The JSON report records input hashes and dependency versions. This run evaluates a seven-day synthetic SAR-participation target on successive account observations from the same AMLSim population.

See [GraphSAGE validation and class weighting](amlsim-graphsage-validation.md) for the separate validation-only comparison.
