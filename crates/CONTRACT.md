# Native engine contract

## Receives
Timestamped transactions, candidate rings, seed IDs and a search budget.

## Provides
Flow hypotheses, residual balances, transaction evidence and search metrics.

## Acceptance
Keep graph, allocation, AFCE and Prism separate. Preserve event IDs and integer capacity. Never mutate the source graph during a counterfactual.

Use contracts/ for shared field definitions. Include a representative example and an invalid or missing-data case with any proposed contract change.
