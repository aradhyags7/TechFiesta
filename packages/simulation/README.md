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
