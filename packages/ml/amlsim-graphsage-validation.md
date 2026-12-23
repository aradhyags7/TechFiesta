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

## Distinct counterparties and fresh holdout

The directed model can give one message per distinct counterparty in each direction. It deduplicates edges after applying the message-history cutoff, preserving reciprocal directions. The graph evidence and L1 features retain every observed transfer. Selection compares the existing balanced seven-day, 80-epoch configuration with distinct-counterparty variants at 3, 7 and 14 days. A second comparison keeps the seven-day graph and tests focal loss with gamma 1 and 2 to downweight easy examples. The selection rule uses validation top-100 hits, then average precision, with the existing model first on an exact tie.

Generate the holdout using the [extract instructions](amlsim-benchmark-extract.md) with `prepare --seed 43` (append `--seed 43` after the checkout and work paths) and set `RANDOM_SEED` to `43` for Java. Use separate directories under `$root` named `amlsim-24k-seed43-v1`, `amlsim-24k-seed43-labels`, and `amlsim-24k-seed43-inputs`. Run the usual label and feature exporters against that extract. Keep account and transaction references scoped to their simulation manifest because the simulator reuses identifiers across runs.

```powershell
$selection = Join-Path $root 'amlsim-24k-fresh-validation.json'
python -B packages/ml/tools/amlsim_fresh_holdout.py tune $root `
  (Join-Path $root 'amlsim-24k-top100-validation.json') $selection
python -B packages/ml/tools/amlsim_fresh_holdout.py evaluate $root $selection `
  (Join-Path $root 'amlsim-24k-seed43-holdout.json')
```

Both models are fitted only on seed 42 training outcomes. Seed 42 validation chooses GraphSAGE, and seed 43 test outcomes provide the final metrics. The evaluator requires distinct ledger hashes and matching split boundaries. LightGBM, the previous GraphSAGE, and the selected GraphSAGE use the same test snapshots and 100-review budget. If the previous model wins selection, it is evaluated once. The experiment checks transfer across two simulations using the same AMLSim generator and target definition.

## Residual self-feature head and diagnostic control

The existing `_DirectedSAGELayer` includes a per-layer linear `root` projection added to incoming and outgoing mean aggregations, but raw account features still pass through two neighborhood-mixing layers and the 8-dimensional embedding bottleneck before reaching the classifier. Setting `residual_self_head=True` adds a zero-initialized linear skip (`nn.Linear(in_channels, 1, bias=False)`) from the transformed 24-dim input features directly to the logits while preserving the 8-dim graph embeddings used for Leiden clustering. A matching `FeatureOnlyMLP` diagnostic control (`train_feature_only_control`) removes message passing while keeping the same transformed inputs, dimensions, loss, optimizer, and seed; it is reported separately and cannot be selected as a graph model.

```powershell
$selection = Join-Path $root 'amlsim-24k-residual-validation.json'
python -B packages/ml/tools/amlsim_residual_experiment.py tune $root `
  (Join-Path $root 'amlsim-24k-top100-validation.json') $selection
python -B packages/ml/tools/amlsim_residual_experiment.py evaluate $root $selection `
  (Join-Path $root 'amlsim-24k-seed44-holdout.json') --holdout-seed 44
```

Selection compares only `previous` and `residual` on seed 42 validation using top-100 hits first, average precision second, lowest first positive rank third, and `previous` on an exact tie. Seed 44 uses the same AMLSim preparation, Java simulation (`RANDOM_SEED=44`), extraction, label export (`amlsim_labels.py <extract> <raw_log> <labels>`), and frozen input generation protocol as earlier seeds, stored under `amlsim-24k-seed44-*` outside Git.

## Message-passing attenuation and gating ablation

Each `_DirectedSAGELayer` supports optional `message_scale` (default `1.0`, nonnegative finite float) and `learnable_message_gates` (default `False`, sigmoid-constrained per-direction scalar parameters initialized to an effective contribution of `0.10` after creating the base layers so shared initial weights match across ablations).

```powershell
$selection = Join-Path $root 'amlsim-24k-message-ablation-validation.json'
python -B packages/ml/tools/amlsim_message_ablation.py tune $root `
  (Join-Path $root 'amlsim-24k-top100-validation.json') $selection
python -B packages/ml/tools/amlsim_message_ablation.py evaluate $root $selection `
  (Join-Path $root 'amlsim-24k-seed45-holdout.json') --holdout-seed 45
```

Validation runs eligible graph configurations (`previous` at `1.0`, `attenuated_025` at `0.25`, `gated_010`) and diagnostic-only controls (`zero_message` at `0.0`, `feature_only` MLP) across predetermined model initialization seeds `42`, `123`, and `2026`, selecting among eligible graph models by mean top-100 hits, mean average precision, lower mean first positive rank, and `previous` on an exact tie. Holdout evaluation compares `lightgbm`, `previous`, and the locked winner using model initialization seed `42` on a fresh unused AMLSim seed (`45`).

## Training-only input standardization

Setting `standardize_inputs=True` on `GraphSAGEConfig` (default `False`) fits per-channel population mean and standard deviation (`InputStandardizer`) strictly from observed confirmed training rows on the `log1p`-transformed feature channels. Missingness indicators remain unchanged, missing entries in active channels remain `0.0`, constant/zero-variance channels (including the three day-precision missing features) remain exact `0.0` with `active_mask=False`, and the exact fitted statistics and SHA-256 hash are reused at validation/test/holdout scoring time.

```powershell
$outDir = Join-Path $root 'amlsim-input-standardization-v1'
python -B packages/ml/tools/amlsim_standardization_experiment.py tune $root `
  (Join-Path $root 'amlsim-24k-top100-validation.json') $outDir
python -B packages/ml/tools/amlsim_standardization_experiment.py evaluate $root `
  (Join-Path $outDir 'amlsim-24k-standardization-validation.json') `
  (Join-Path $outDir 'amlsim-24k-seed46-holdout.json') --holdout-seed 46
```

Validation compares `previous` (unstandardized, `1.0`), `std_previous` (standardized, `1.0`), and `std_attenuated_025` (standardized, `0.25`) alongside diagnostic-only `std_feature_only` and reference `lightgbm` across init seeds `42`, `123`, and `2026`. Holdout evaluation locks init seed `42` and verifies the fitted standardizer SHA-256 on fresh unused AMLSim seed `46`.
