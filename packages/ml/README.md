# Graph learning

Point-in-time account features and historical graph → Account scores, embeddings, candidate rings and model explanations.

Read [the local contract](CONTRACT.md) and [scope rules](AGENTS.md) before working here.

## Historical transaction input

`stratum_ml.graphs.snapshot.build_transaction_snapshot` reads validated v1 transaction records from one dataset. Pass the snapshot ID, dataset ID, and UTC cutoff. The result retains directed transfers through the cutoff, with source transaction IDs, currencies, integer minor units, and original timestamps. Identical copies of a transaction collapse by ID. Different transfers at the same timestamp remain separate, and the ID sort provides stable display order for timestamp ties.

The [shared fixture](../../contracts/fixtures/minimal/transactions.json) supplies event time. For sources with observation times, the producer must also restrict the input to what was known at the cutoff. Training labels travel separately.

From the repository root in PowerShell, run the snapshot checks with the Python standard library.

```powershell
$env:PYTHONPATH = 'packages/ml/src'
python -B -m unittest discover -s packages/ml/tests -v
```
