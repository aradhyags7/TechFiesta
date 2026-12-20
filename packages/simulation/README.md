# Scenario design

Scenario, version and random seed → Synthetic events and a separate ground-truth file.

Read [the local contract](CONTRACT.md) and [scope rules](AGENTS.md) before working here.

## Generate baseline accounts

Add `packages/simulation/src` to your Python import path, then call:

```python
from stratum_simulation.accounts import generate_accounts

accounts = generate_accounts(dataset_id="synthetic-01", seed=42, account_count=6)
```

The generator samples fictional account categories and opening balances from a
seed. Opening balances are in minor units of the simulation's currency. Their
uniform range of 0 to 1,000,000 is a baseline assumption. Category and opening
balance are internal simulation fields.

## Generate baseline transfers

```python
from datetime import datetime, timezone

from stratum_simulation.transactions import generate_transactions

transactions = generate_transactions(
    accounts,
    seed=42,
    event_count=12,
    start_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
    currency="INR",
)
```

The baseline schedules one transfer per minute. Each transfer selects a funded
sender and a distinct recipient from the same dataset, then samples a positive
amount in minor units up to the sender's available funds and the v1 transaction
limit. Each call generates the complete stream for its dataset, with IDs scoped
to that dataset.

## Export and validate the ingestion fixture

[The baseline fixture](tests/fixtures/baseline.transactions.json) contains 12
transfers between six seeded synthetic accounts. It uses the same JSON array
format as the [shared minimal transaction fixture](../../contracts/fixtures/minimal/transactions.json).

From the repository root in PowerShell, regenerate the sample and run the
simulation tests:

```powershell
$env:PYTHONPATH = "packages/simulation/src"
python -m stratum_simulation.export_baseline baseline.transactions.json
python -m pip install -r packages/simulation/requirements-test.txt
python -m pytest packages/simulation/tests
```

The tests compare the export to the checked-in fixture and validate each
record against the shared v1 transaction schema with date-time checks enabled.

## Export a fan-in scenario

With the same Python import path, export the seeded scenario to a new directory:

```powershell
python -m stratum_simulation.export_fan_in fan-in-fixture
```

The run plants three transfers to a common recipient within a 12-transfer
stream. It reserves the planted amounts from opening balances before
generating background transfers.

- Give ingestion only `fan-in-fixture/engine/transactions.json`.
- Give evaluation `fan-in-fixture/evaluation/ground-truth.json`. The v1
  truth record identifies the scenario, ring and planted transaction IDs.

For a custom run, call `stratum_simulation.fan_in.generate_fan_in` with your
dataset ID, seed, account count, event count, start time and currency. The
event count includes the three planted transfers.

## Select a scenario

From the repository root, use the same import path to export a scenario:

```powershell
python -m stratum_simulation.export_scenario circular-network circular-fixture --dataset-id synthetic-02
```

Choose a distinct, opaque dataset ID for each fixture that will be ingested
together. The sample exporter defaults to seed 42, six accounts and 12
transfers. Override these with `--seed`, `--account-count` and `--event-count`.
The event count includes both scheduled and background transfers.

| Scenario | Scheduled activity |
| --- | --- |
| `normal` | Background transfers with empty evaluation labels |
| `fan-in` | Three senders pay a common recipient |
| `fan-out` | One sender pays three recipients |
| `gather-scatter` | A common recipient collects and redistributes funds |
| `scatter-gather` | Funds are distributed and then reconsolidated |
| `multi-layer-chain` | Funds move through four successive transfers |
| `circular-network` | Three transfers return funds to the starting account |
| `connected-networks` | A bridge transfer joins two groups |
| `merchant-exposure` | A scheduled merchant payment stays outside the planted labels |
| `gradual-emergence` | One, two and three planted transfers appear in successive windows |

Gradual emergence requires at least nine events. The v1 ground-truth file
identifies the planted transfers and rings as lists scoped to the scenario.
Detailed account roles and per-ring membership require a shared contract change.

## Combine scenarios in one fixture

Select all ten scenarios or add selected scenarios with repeated `--also`
arguments:

```powershell
python -m stratum_simulation.export_scenario all combined-fixture --dataset-id synthetic-03
python -m stratum_simulation.export_scenario normal selected-fixture --also fan-in --also merchant-exposure --dataset-id synthetic-04
```

The account and event counts apply **per scenario** in a combined run, so
the default full fixture has 120 transfers. The transaction file contains
one chronological stream under the requested dataset ID. Account IDs are
distinct across scenarios, and simultaneous events are ordered reproducibly
from the seed. The evaluation file contains an array of v1 ground-truth
records with one record per selected scenario. Transaction references in
these records use the final IDs assigned in the combined stream.

Send only `engine/transactions.json` to ingestion. Keep
`evaluation/ground-truth.json` with the corresponding dataset for evaluation.
