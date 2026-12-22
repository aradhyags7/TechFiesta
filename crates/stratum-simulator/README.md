# Seeded schedule execution

The native kernel executes transfers supplied by Mayur’s scenario module.
It owns ordering, integer amount draws, currency-specific balances and
v1 transaction output. The [fixture](tests/schedule.json) is an internal
adapter example. Mayur retains ownership of agents, scenarios and evaluation
truth. No truth file, role or case label belongs in this input.

From the repository root, after building the CLI, run

```powershell
Get-Content -Raw crates/stratum-simulator/tests/schedule.json | & crates/target/debug/stratum-cli.exe simulate
```

In Python, install the current wheel and call
`stratum_native.generate_simulation(schedule)` with the parsed object.

## Schedule contract

* Supply the closed v1 scenario and configuration, a nonempty
  `generator_version`, explicit opening balances and one intent per event.
  Both scenario IDs must match and synthetic must be true. Use a fresh
  dataset ID for each distinct generated dataset.
* Use opaque account IDs, a unique sequence per intent, UTC timestamps
  and inclusive positive minor-unit ranges. Equal bounds give a fixed
  transfer. The source and destination each need a starting balance
  in the declared currency. Zero opening balances are allowed.
* The executor validates the schedule before applying debits. It executes
  in timestamp and sequence order. No overdrafts, self-transfers or FX
  are allowed. A failure returns no partial batch.
* The schedule-v1 draw uses the first eight bytes of SHA-256 over the
  ASCII domain amount-v1, seed and sequence, both unsigned 64-bit big
  endian. Reduce modulo the inclusive range size and add its minimum.
  Event IDs use an independent event-v1 domain and a second SHA-256 pass.
  The algorithm gives reproducible fixtures. It makes no distributional
  parity claim about a future Python generator.

## Output boundary

Pass only `batch` and the separate `source_sequence` ordering map to
ingestion. Retain `result`, `generator_version` and `kernel_version` in the
simulation run context. Never use scenario metadata to construct evidence
or decide seeds. The producer must choose neutral account and dataset IDs
and avoid encoding planted labels in sequence values.

The CLI and Python adapter report `invalid_schedule`, `insufficient_funds`
or `balance_overflow`. The simulation result follows v1. The schedule
envelope remains internal until reviewed with the simulation owner.
