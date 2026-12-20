# Network intelligence

Candidate rings, reconstructed flows and historical snapshots → Roles, exposure, fingerprints, cross-ring leads and timelines.

Read [the local contract](CONTRACT.md) and [scope rules](AGENTS.md) before working here.

## Load Spectra fixture inputs

[The Spectra fixture](tests/fixtures/spectra-inputs.json) contains a candidate
ring, snapshot, observed graph, transactions and two overlapping AFCE runs.
Each record follows its matching v1 schema.

Validate incoming records against their shared schemas before passing the
decoded records to `stratum_intelligence.spectra.inputs.load_spectra_inputs`.
The loader checks cross-record references and keeps each request/result pair
in its own run. Allocation IDs are scoped to a run. The loader retains the
candidate score, timestamp text, evidence IDs and budget-exhausted flag.
Cross-ring flows are included when their transactions belong to the selected
snapshot graph.

The fixture represents each competing hypothesis with a separate run ID.
Representing multiple alternative hypotheses under a single run would
require an upstream discriminator.

Run the fixture and join tests from the repository root in PowerShell:

```powershell
$env:PYTHONPATH = "packages/intelligence/src"
python -m pip install -r packages/intelligence/requirements-test.txt
python -m pytest packages/intelligence/tests
```

## Compute Spectra features

Pass the loaded inputs to `stratum_intelligence.spectra.features.compute_features`
to get one feature record per candidate ring account. In-degree and out-degree
count distinct observed senders and recipients, including counterparties
outside the ring. A counterparty seen in both directions counts once in the
combined count. Self-transfers contribute to both monetary totals and do not
count toward degree.

Observed amounts are grouped by currency. Attributed amounts are grouped by
AFCE run and then by currency. Each total uses integer minor units. Net
retention is incoming minus outgoing. Pass-through and retention ratios divide
outgoing and net retention, respectively, by incoming. A zero inflow leaves
both ratios undefined. Ratios describe snapshot aggregates and remain
unclipped when outgoing exceeds incoming.

## Compute Spectra timing

`stratum_intelligence.spectra.temporal.compute_temporal_features` counts
observed transfers and measures the activity span and mean and median gaps
between events. It includes events at the snapshot cutoff and excludes
later events. A single event has a zero span and no interarrival gaps.

The shared v1 allocation format has no incoming-to-outgoing link, so the
default result leaves holding time unknown. When such a link is available
from a trusted source, pass it as an internal `HoldingLink` with the run ID,
both allocation IDs and the matched amount in minor units. Holding summaries
are per run and currency. The mean is weighted by the matched amount, and
the median is the earliest duration at which at least half the matched
amount has accumulated. The linked amounts must fit within both allocation
capacities across all matches in the run.
