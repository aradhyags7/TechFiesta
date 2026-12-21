# Graph learning

Point-in-time account features and historical graph → Account scores, embeddings, candidate rings and model explanations.

Read [the local contract](CONTRACT.md) and [scope rules](AGENTS.md) before working here.

## Historical transaction input

`stratum_ml.graphs.snapshot.build_transaction_snapshot` reads validated v1 transaction records from one dataset. Pass the snapshot ID, dataset ID, and UTC cutoff. The result retains directed transfers through the cutoff, with source transaction IDs, currencies, integer minor units, and original timestamps. Identical copies of a transaction collapse by ID. Different transfers at the same timestamp remain separate, and the ID sort provides stable display order for timestamp ties.

The [shared fixture](../../contracts/fixtures/minimal/transactions.json) supplies event time. For sources with observation times, the producer must also restrict the input to what was known at the cutoff. Training labels travel separately.

## Account features

`stratum_ml.features.build_account_features` takes a transaction snapshot and a currency. It returns a batch with the source dataset, snapshot, cutoff, currency, and registry version. Use `FEATURE_NAMES` for the fixed vector order or `row.as_dict()` for named values. An optional point-in-time account roster includes accounts without transfers. Optional opening timestamps provide account age in days.

Activity windows cover `(as_of - window, as_of]` in the selected currency. The registry has 12 features covering 24-hour and 7-day inbound and outbound counts, 7-day integer minor-unit totals and distinct counterparties in both directions, 7-day outflow divided by inflow, median forwarding delay, minutes since last known activity, and account age. Forwarding delay measures time to the next strictly later outbound transfer in the same 7-day window. It measures timing only. The ratio is zero when there is inflow and zero outflow, and missing when inflow is zero. Missing delay, activity history, and account age are `None` in the internal rows. The shared `ml/features` contract requires numeric values, so the internal rows need an explicit missing-value encoding before export.

## L1 rule baseline

`stratum_ml.baselines.rules.score_rule_baseline` takes an account feature batch and optional `RuleThresholds`. The output carries the dataset, snapshot, cutoff, currency, feature version, rule version, and thresholds. Each account includes a heuristic score, the triggered rule IDs, and the feature values for each evaluation.

| Rule ID | Default trigger |
|---|---|
| `rapid_forwarding` | 7-day median forwarding-delay proxy at or below 60 minutes |
| `high_pass_through` | 7-day outflow/inflow ratio from 0.80 through 1.00 |
| `high_velocity` | At least 10 inbound and outbound transfers combined in 24 hours |

The score is the number of triggered rules divided by three. An evaluation is `None` if a required feature is unavailable and contributes zero points. Thresholds are provisional and can be supplied per run. Scores are investigation leads for human review.

## Chronological split for supervised models

`stratum_ml.training.split.build_chronological_split` takes feature batches from one dataset, currency, and feature registry, a separate collection of `AccountLabel` records, and three UTC boundaries. The returned split retains the boundaries and each row's original snapshot and feature cutoff.

| Partition | Cutoff range | Use labels available before |
|---|---|---|
| Train | Before `validation_start` | `validation_start` |
| Validation | From `validation_start` up to `test_start` | `test_start` |
| Test | From `test_start` up to `evaluation_end` | `evaluation_end` |

Each range includes its start when one is specified and excludes its end. Labels join by dataset, snapshot, and account ID. The latest label before the partition freezes applies, including a revision to unknown or disputed. `supervised_examples` includes only confirmed positives (`1`) and confirmed negatives (`0`). The full partition also retains unknown, disputed, and unavailable examples with `target=None`. Feature rows carry their original values and order. Accounts can recur across snapshots and partitions, so this split measures performance on later observations.

The synthetic [snapshot fixture](tests/fixtures/chronological_split.json) and [label sidecar](tests/fixtures/chronological_labels.json) exercise the contract without production data. The sidecar format is internal to ML. For project datasets we still need the agreed target definition, label availability timestamps, and split dates.

See the [NFPC onboarding notes](nfpc-onboarding.md) for the data handoff and the preflight coverage report.

## L2 LightGBM baseline

`stratum_ml.baselines.lightgbm.train_lightgbm` takes a chronological split and a model version. It fits a binary booster using only confirmed training examples, in registry order. The numerical matrix converts `None` to `NaN` and retains numeric zeros. The starter settings use CPU boosting for up to 50 rounds, with `min_data_in_leaf=20` and `min_data_in_bin=3`. The tests lower the leaf and bin limits to one and use 12 rounds to exercise splits on the two training rows in the synthetic fixture.

`score_lightgbm` takes the fitted model and a compatible feature batch from the training freeze or later. It returns a score for each account with the snapshot, cutoff, and model version. Scores are uncalibrated binary-model outputs. The fitted booster stays in memory for model attribution. The [LightGBM Python API](https://lightgbm.readthedocs.io/en/v4.6.0/Python-API.html) defines the training and scoring interface.

`stratum_ml.explainability.lightgbm_shap.explain_lightgbm` takes the same model and feature batch as scoring. It returns a base value, raw margin, and signed contribution for every feature in registry order, alongside each observed feature value. It carries the dataset, snapshot, feature version, and model version. The [native LightGBM contribution API](https://lightgbm.readthedocs.io/en/v4.6.0/Parameters.html#predict_contrib) supplies TreeSHAP values with the base value in the final column. The explainer checks that the base value plus contributions equals the raw margin within `1e-10` absolute or relative tolerance. Applying the sigmoid to the raw margin gives the score returned by `score_lightgbm`. Contributions describe the fitted model and carry no financial attribution.

## L3 graph inputs

`stratum_ml.graphs.account_graph.build_account_graph` takes a transaction snapshot and its matching feature batch. Nodes are ordered by account ID within each snapshot. `node_values` and `missing_mask` align by node and by the existing 12-feature registry. Missing values use a zero placeholder with a `True` mask entry, and observed zeros have a `False` entry. Keep the mask alongside the values when preparing model inputs. Labels remain in the separate chronological split.

`forward_edge_index` stores source indices in its first row and destination indices in its second row. Each column aligns with an original transaction in `transfers`. The graph includes observed transfers in the batch currency through the cutoff and keeps parallel transactions and isolated accounts. `reverse_edge_index` swaps the two index rows for a separate message-passing relation. Use `transfers` for observed direction, IDs, timestamps, and amounts. Account indices belong to their snapshot. Join across snapshots by dataset and account ID.

## L3 supervised GraphSAGE

`stratum_ml.training.graphsage.train_graphsage` accepts historical training graphs, a chronological split, and a model version. It joins confirmed training targets to nodes by snapshot and account ID. Unlabelled accounts remain in the graph as neighbors. Two GraphSAGE layers use distinct incoming and outgoing mean aggregations plus a single root projection per layer. Each node input concatenates the 12 `log1p`-transformed numeric features and 12 missingness indicators, with no statistics estimated from held-out graphs. The classifier uses binary cross-entropy with logits on confirmed training nodes. The [PyG SAGEConv API](https://pytorch-geometric.readthedocs.io/en/2.7.0/generated/torch_geometric.nn.conv.SAGEConv.html) supplies the neighbor aggregations.

`score_graphsage` accepts the fitted CPU model and a compatible graph from the training freeze or later. It returns each account's sigmoid score and embedding, with the dataset, snapshot, cutoff, feature version, and model version. The synthetic fixture uses four embedding dimensions for the smoke test. This full-graph run checks the model path on the fixture. NFPC-scale training and comparison remain separate work.

## Held-out ranking comparison

`stratum_ml.evaluation.ranking.evaluate_test_ranking` takes the chronological split, all test snapshot scores from one model version, and a positive review budget. Evaluate LightGBM and GraphSAGE against the same split and budget. The evaluator checks dataset, snapshot, cutoff, currency, feature version, and account coverage before calculating metrics. Only confirmed targets contribute to the metrics. Coverage counts include accounts with unavailable, unknown, or disputed targets.

Average precision weights each distinct score threshold's precision by its increase in recall. Equal scores enter together. Precision and recall at the review budget rank eligible rows by decreasing score, breaking ties by snapshot ID then account ID. The budget counts account-snapshot observations across the test partition. When a test partition contains no confirmed positives, average precision and recall are undefined. The synthetic fixture checks evaluation mechanics with one positive and one negative. NFPC evaluation requires the larger locked cohort.

## L5 Leiden candidate rings

`stratum_ml.discovery.leiden.detect_candidate_rings` takes an account graph and the matching GraphSAGE score and embedding batch. It projects observed transfers onto undirected account pairs, collapsing parallel transfers and both directions into one pair and dropping self-links. Each pair with positive cosine similarity receives that similarity as its weight. Leiden partitions the resulting graph using a fixed seed and a configurable resolution. [Leiden partition API](https://leidenalg.readthedocs.io/en/stable/reference.html#leidenalg.find_partition)

A candidate requires at least two accounts. Its score is the arithmetic mean of its members' GraphSAGE scores. The stable ID is derived from the dataset, snapshot, model version, and sorted membership. `as_v1_record()` emits the closed [candidate-ring contract](../../contracts/schemas/v1/ml/candidate-ring.schema.json). The batch carries model and projection provenance. Candidate scores are investigation leads. The source graph remains available with original directed transfers and transaction IDs.

`stratum_ml.discovery.seeds.suggest_seed_transactions` takes the matching graph and candidate batch and returns separate seed hints. It prioritizes transfers whose recipient has a strictly later same-currency outgoing transfer within `max_forward_gap_seconds` (600 by default). Within each priority group it prefers incoming boundary transfers, then internal transfers, ordered by timestamp and transaction ID. The worker should set the hint window to the smaller of the AFCE gap and horizon. The hint establishes a possible continuation for search. AFCE verifies the path and attribution. Outgoing-only seeds and self-transfers are excluded. The default is one seed per ring. Supply a run ID and state budget to `as_afce_request()` to build a [v1 engine request](../../contracts/schemas/v1/engine/afce-request.schema.json).

### Native AFCE fixture check

`stratum_ml.inference.handoff.prepare_worker_handoff` takes a fitted GraphSAGE model and a complete account graph for one snapshot. It returns v1 risk-score and embedding records, an inference result referencing the score IDs, and Leiden candidates paired with observed seed hints. The enclosing Python object carries dataset, snapshot, cutoff, and model metadata. Persist embeddings with their dataset and snapshot context because the standalone v1 embedding record has no snapshot field. Score IDs are stable for the same dataset, snapshot, currency, model version, and account. Use a fresh model version when the fitted model changes. The worker owns scheduling, storage, and publication.

Build `stratum-cli` from the engine checkout at `fdfd14e6a3a00d533483d2695fb87ed42983d900` with `cargo build --manifest-path crates/Cargo.toml -p stratum-cli`. Run the smoke check from the ML checkout with that binary and the local ML dependencies. It refits GraphSAGE on the synthetic training graph, consumes the worker handoff on the held-out snapshots, and sends each candidate job through the native CLI adapter. It validates the shared v1 records, checks the returned path and attributed amount, and checks that an unknown seed is rejected. The fixture uses retrospective event-time visibility.

```powershell
python -m pip install 'jsonschema>=4.20,<5'
$env:PYTHONPATH = 'packages/ml/src'
$env:OMP_NUM_THREADS = '1'
python -B packages/ml/tests/run_afce_fixture.py 'C:/path/to/engine/crates/target/debug/stratum-cli.exe'
```

### L9 Spectra and Aegis fixture check

Use Mayur's `feature/network-analytics` checkout at `89f13b6a343a0312f08b04a24ea896215a4fcbf6`. Spectra receives the original Leiden candidate, graph, snapshot, observed transactions, and the v1 AFCE request, result, and allocations for one witness. The smoke check maps native `support.transitions` to holding links by resolving both transaction IDs to allocation IDs within that witness. Aegis consumes the resulting Spectra object, and the check resolves its evidence IDs to the same run. The synthetic fixture exercises verified forwarding. It contains no planted merchant bystander.

```powershell
$intelligenceCheckout = 'C:/path/to/mayur-checkout'
python -m pip install -r (Join-Path $intelligenceCheckout 'packages/intelligence/requirements.txt')
$env:PYTHONPATH = 'packages/ml/src;' + (Join-Path $intelligenceCheckout 'packages/intelligence/src')
$env:OMP_NUM_THREADS = '1'
python -B packages/ml/tests/run_afce_fixture.py 'C:/path/to/engine/crates/target/debug/stratum-cli.exe' --l9
```

Add `--report` and a new local JSON path to export a synthetic handoff report after both snapshots pass. The report includes the model configuration, split cutoffs, fixture and native binary hashes, library versions, score and embedding records, candidate, and AFCE response for each snapshot. With `--l9`, the run summary includes Spectra and Aegis results. Keep the generated report outside Git. Its `synthetic_fixture` mode identifies the source of the results.

```powershell
$report = Join-Path $env:TEMP ('techfiesta-ml-fixture-' + [guid]::NewGuid().ToString() + '.json')
python -B packages/ml/tests/run_afce_fixture.py 'C:/path/to/engine/crates/target/debug/stratum-cli.exe' --l9 --report $report
```

### AMLSim planted validation

For the account-scale dataset, see the [AMLSim 24K-account extract and manifest](amlsim-benchmark-extract.md).

Use IBM's [AMLSim sample at `7338a4b`](https://github.com/IBM-Labs/AMLSim/tree/7338a4bcb1af9bcfea2201ad7daccfe2a4d569ca/sample/outputs) and the same native CLI and intelligence checkout as above. The runner reads `sample/outputs/tx.csv` as historical background, preserving source row identifiers with an `ibm-` prefix. The fixture maps simulation steps to UTC days from 2017-01-01 and represents amounts as USD cents. It adds one training-only scenario and two held-out chains with merchant payment history. The [held-out truth](tests/fixtures/amlsim_planted_truth.json) is read after GraphSAGE scores the snapshot and Leiden produces candidates.

The report matches each planted group to its best unused candidate with Jaccard overlap of at least 0.5, then follows the candidate's automatic seed through AFCE. It checks the expected path and integer amount, pass-through and exit roles, and merchant bystander assessment on the detected candidates. A separate positive control supplies the known review neighborhood and planted seed and checks the same outcomes. It reports control findings separately from detection results.

```powershell
python -B packages/ml/tests/run_amlsim_validation.py 'C:/path/to/AMLSim/sample/outputs/tx.csv' 'C:/path/to/engine/crates/target/debug/stratum-cli.exe'
```

### L10 hard-link handoff fixture

Add `--l10-fixture <new-local-json-path>` to the AMLSim command to generate proposed Nexus test cases. The fixture uses the two detected planted rings and another detected ring as an unlinked control. Fictional identity observations are added after scoring and discovery. The proposed cases cover shared address, PIN, and customer identifiers, an unrelated control ring, equal tokens in different identifier namespaces, and a late identifier. The input observation layout is fixture-local. Expected links and operations are checked against the existing v1 output schemas. Consumers should compare linked ring membership and evidence references, with operation ID assignment handled by Nexus.

The combined case below tests the verified `contact` association supported by Nexus at `21ca42c`. The address, PIN, and customer examples remain proposed handoff cases pending agreement on how to represent those identity types in Nexus. Shared-coordinator linking needs a supported input and an agreed ring scope. Shrikar's production handoff must supply opaque identity keys, their availability, and resolvable evidence provenance.

### L11 weekly replay fixture

Use Mayur's intelligence checkout at `21ca42caeb711b035825ea59e22dc336e680fc68`. The runner generates ten weekly snapshots each for two sustained activity shifts and one steady control. The candidate records are fixture inputs with changing per-snapshot IDs and stable membership. Chronos joins their lineage, estimates a shift using seven-day cadence, and confirms it when the next window arrives. The fixture simulates each snapshot's availability one hour after its cutoff and uses that time for recorded detections. `ruptures` PELT uses the same weekly counts with L2 cost, minimum segment length 2, stride 1, and penalty 12. Its final endpoint is excluded from change-point results. The [planted timestamps](tests/fixtures/weekly_replay_truth.json) are compared after both methods run.

Run this check with Python 3.11 and the pinned `ruptures` version. The optional report includes ordered snapshot IDs, weekly counts, cutoff dates, and validated emergence records for the timeline handoff.

```powershell
$intelligenceCheckout = 'C:/path/to/mayur-checkout'
python -m pip install -r (Join-Path $intelligenceCheckout 'packages/intelligence/requirements.txt') 'ruptures==1.1.10'
$env:PYTHONPATH = Join-Path $intelligenceCheckout 'packages/intelligence/src'
python -B packages/ml/tests/run_weekly_replay.py
```

### L7 alert text handoff

`stratum_ml.explainability.alert.render_alert` takes a case ID, the original Leiden candidate, and the matching native AFCE response. It emits the existing [v1 explanation record](../../contracts/schemas/v1/investigation/explanation.schema.json), with the text and selected evidence ID, for Sameera's React dashboard. Display the text as plain text. The renderer reconciles the selected witness's paths, source amount, allocations, and evidence references. When multiple published witnesses exist, the caller selects one evidence ID. Uncertified runs omit attribution claims.

The native fixture check validates an explanation on each held-out snapshot and includes it in `--report` output. Add `--l9` to include verified Spectra role proposals and Aegis review data from the same fixture run.

`run_combined_case_alert.py` reuses the early weekly replay case and the same Chronos checkout. It uses the final weekly candidate for a native AFCE run and a Nexus operation based on two verified fictional contact associations. The alert checks the operation's snapshot and identifier evidence, and joins Chronos's emergence to the current candidate through its original ring lineage. The closed explanation cites the AFCE and Nexus evidence IDs. The optional local report also retains the v1 timeline and emergence records, which carry dates and ring identity separately from evidence IDs.

```powershell
$env:PYTHONPATH = 'packages/ml/src;' + (Join-Path $intelligenceCheckout 'packages/intelligence/src')
python -B packages/ml/tests/run_combined_case_alert.py 'C:/path/to/engine/crates/target/debug/stratum-cli.exe'
```

### Phase 1 synthetic validation

Run the AMLSim detection and native AFCE review, four known-topology L9 controls (collector, distributor, consolidator, and coordinator), and the weekly replay and combined alert from one command. The role controls require AFCE to attribute the topology's observed transfers before Spectra classifies the target. The combined case checks that verified contact evidence forms an operation, that verification after the cutoff cannot form that operation, and that the timeline in the alert handoff matches the separately checked Chronos and PELT replay. AMLSim detection and the weekly alert replay use separate fixtures.

Use the AMLSim sample, native binary, and intelligence checkout pinned above (`7338a4b`, `fdfd14e`, and `21ca42c`, respectively). Use Python 3.11 with `requirements-graphsage.txt`, `requirements-leiden.txt`, the intelligence requirements, `jsonschema>=4.20,<5`, and `ruptures==1.1.10`. The combined check was verified with `torch==2.9.1` and `torch-geometric==2.7.0`.

```powershell
$env:PYTHONPATH = 'packages/ml/src;' + (Join-Path $intelligenceCheckout 'packages/intelligence/src')
$env:OMP_NUM_THREADS = '1'
$report = Join-Path $env:TEMP ('techfiesta-phase1-validation-' + [guid]::NewGuid() + '.json')
python -B packages/ml/tests/run_phase1_synthetic_validation.py 'C:/path/to/AMLSim/sample/outputs/tx.csv' 'C:/path/to/engine/crates/target/debug/stratum-cli.exe' --report $report
```

The optional report is written after all checks pass. It includes hashes of the AMLSim sample and native executable, library versions, role results, and the combined case records. Keep it outside Git.

See the [worker and React handoff](integration-handoff.md) for the record joins, review-action examples, and checked synthetic export.

From the repository root in PowerShell, install the [LightGBM](requirements-lightgbm.txt), [GraphSAGE](requirements-graphsage.txt), and [Leiden](requirements-leiden.txt) dependencies in a local Python environment and run the ML checks there.

```powershell
python -m pip install -r packages/ml/requirements-lightgbm.txt -r packages/ml/requirements-graphsage.txt -r packages/ml/requirements-leiden.txt
$env:PYTHONPATH = 'packages/ml/src'
$env:OMP_NUM_THREADS = '1'
python -B -m unittest discover -s packages/ml/tests -v
```
