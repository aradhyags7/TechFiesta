# AMLSim account labels and chronological split

The supervised target is **participation as either endpoint of an observed simulator SAR-tagged transfer in the next seven calendar days**, conditional on the account having a linked transfer on or before the feature cutoff. The target is specific to each account and outcome window. Use the scheduled alert-member list separately for ring evaluation.

| Status | Evidence | Availability |
|---|---|---|
| `confirmed_positive` | A tagged transfer inside the outcome window for an account with prior linked activity. | Midnight UTC after the first qualifying event day. |
| `confirmed_negative` | An account with prior linked activity has no tagged transfer in the complete seven-day outcome window. | Midnight UTC at the end of the window. |
| `unknown` | The account had no observed linked transfer through the snapshot cutoff. | At the start of the outcome window, when eligibility is known. These rows have no supervised target. |

Each snapshot ends at `23:59:59Z` on its feature date. The next calendar day starts the outcome window, and its end is exclusive. An account can appear in multiple snapshots and have different targets across windows. This plan evaluates subsequent observations from the same simulated population.

| Cohort | Feature dates in 2017 (UTC) | Exclusive label freeze |
|---|---|---|
| Train | January 14, January 21, January 28 | February 6 at `00:00Z` |
| Validation | February 11, February 18 | February 27 at `00:00Z` |
| Test | March 4, March 11, March 18 | April 2 at `00:00Z` |

The first two freeze dates are also the next cohort's lower bound. All seven-day outcomes mature strictly before the relevant freeze, with gaps between cohorts to keep training outcomes inside their cohort. The source timestamps have day precision.

## Build and verify locally

From the repository root, using the [24K extract](amlsim-benchmark-extract.md) and its original simulator working directory:

```powershell
$env:PYTHONPATH = 'packages/ml/src'
$root = Join-Path $env:LOCALAPPDATA 'STRATUM/benchmarks'
python -B packages/ml/tools/amlsim_labels.py `
  (Join-Path $root 'amlsim-24k-v1') `
  (Join-Path $root 'amlsim-24k-simulation/outputs/amlsim-24k/tx_log.csv') `
  (Join-Path $root 'amlsim-24k-labels-v1')
```

`account-labels.jsonl` contains the internal `AccountLabel` fields. `label-provenance.jsonl` records the basis of each label separately. Join these files by `(dataset_id, snapshot_id, account_id)`. Positive provenance identifies the first qualifying transaction and alert. `split-plan.json` records the snapshot IDs, windows, boundaries, coverage and hashes. Keep these artifacts outside Git and pass only `account-labels.jsonl` to the label input of the splitter.

The command verifies the extract hashes and checks the rejected source records for excluded alert events that could invalidate negative outcomes. It then joins the sidecar through the existing chronological splitter with roster-only placeholder rows. It checks the expected target for every row and exercises both exactly-at-freeze and after-freeze revisions for each snapshot. This checks the label and split plumbing before feature generation and model fitting.

Use the [point-in-time input exporter](amlsim-benchmark-inputs.md) to build the feature batches and directed edges for these cutoffs.
