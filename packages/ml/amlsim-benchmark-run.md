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

## Frozen test comparison with the selected model

Keep the original benchmark report from the command above. Run the selected GraphSAGE configuration using the completed validation report, then compare the two test reports:

```powershell
$selection = Join-Path $root 'amlsim-24k-graphsage-validation.json'
$selected = Join-Path $root 'amlsim-24k-benchmark-selected-7d.json'
python -B packages/ml/tools/amlsim_benchmark.py `
  (Join-Path $root 'amlsim-24k-v1') `
  (Join-Path $root 'amlsim-24k-labels-v1') `
  (Join-Path $root 'amlsim-24k-inputs-v1') `
  $selected --review-budget 100 --graphsage-selection $selection
python -B packages/ml/tools/compare_amlsim_test.py `
  (Join-Path $root 'amlsim-24k-benchmark-v1.json') $selected $selection
```

The comparison checks the input and selection hashes, runtime, split coverage, and exact LightGBM reference metrics before reporting the three rankings. Each model must score the same test cohort at the same review budget. The selected test run uses the configuration chosen on validation without further tuning.

## Test the top-100 validation winner

Use the [top-100 validation report](amlsim-graphsage-validation.md#top-100-follow-up) to select the best standalone GraphSAGE. In this experiment it used balanced positive-class weighting, seven days of message history, and 80 epochs. The same frozen test cohort has already been evaluated for earlier models. This run compares configurations on that cohort.

```powershell
$top100Selection = Join-Path $root 'amlsim-24k-top100-validation.json'
$balanced = Join-Path $root 'amlsim-24k-benchmark-balanced-7d-80epochs.json'
python -B packages/ml/tools/amlsim_benchmark.py `
  (Join-Path $root 'amlsim-24k-v1') `
  (Join-Path $root 'amlsim-24k-labels-v1') `
  (Join-Path $root 'amlsim-24k-inputs-v1') `
  $balanced --review-budget 100 --graphsage-selection $top100Selection
python -B packages/ml/tools/compare_amlsim_test.py `
  (Join-Path $root 'amlsim-24k-benchmark-v1.json') $balanced $top100Selection --previous $selected
```

`--previous` compares against the earlier validation-selected GraphSAGE test report. The comparison verifies its selection hash and requires identical LightGBM metrics and test coverage across the reports.
