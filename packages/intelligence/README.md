# Network intelligence

Candidate rings, reconstructed flows and historical snapshots → Roles, exposure, fingerprints, cross-ring leads and timelines.

Read [the local contract](CONTRACT.md) and [scope rules](AGENTS.md) before working here.

## Run Spectra and inspect the Aegis handoff

From the repository root in PowerShell, run the synthetic example:

```powershell
$env:PYTHONPATH = "packages/intelligence/src"
python -m pip install -r packages/intelligence/requirements.txt
python -m stratum_intelligence.spectra.pipeline packages/intelligence/tests/fixtures/spectra-aegis-inputs.json
```

The command validates each input record against the checkout's v1 schemas,
joins the records and prints a JSON array of validated account roles in
account ID order. The [input fixture](tests/fixtures/spectra-aegis-inputs.json)
and [expected roles](tests/fixtures/spectra-aegis-roles.json) cover three
accounts in the same snapshot.

| Account | Spectra proposal | Evidence for review |
| --- | --- | --- |
| B | collector | Two attributed senders and 155 attributed minor units across 250 observed incoming and outgoing units |
| L | unknown | 5 of 200 incoming minor units are attributed to this run |
| M | bystander | Three payers, one active in the reconstructed flow and no allocation to M |

For Python callers, pass the decoded fixture to
`stratum_intelligence.spectra.pipeline.run_spectra`. The result exposes
`account_roles()` for the six-field v1 records, `proposals` for explanations
and evidence IDs, and `inputs` for the original snapshot and separate
reconstructions. Aegis can match each role by snapshot, ring and account ID
and inspect exposure by run and currency. Role confidence measures rule
support. Exposure uses financial amounts from the corresponding run.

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

### Consume ordered native AFCE paths

Pass the original v1 Spectra payload and the native v4 manifest for each
selected AFCE run. `NativeManifest` pairs the worker-supplied manifest with
its original digest for provenance.

```python
from stratum_intelligence.spectra.native_paths import NativeManifest
from stratum_intelligence.spectra.pipeline import run_spectra

spectra = run_spectra(
    payload,
    native_manifests=[NativeManifest(native_manifest, manifest_sha256)],
)
```

`spectra.native_paths` keeps every lead and the transaction IDs in each path
in native order. A path entry such as `[["z-in", "a-out"], 50]` attributes
50 minor units to that directed sequence. Evidence transaction lists can
be in a different order. The reader checks the snapshot, run, currency,
transfer direction, and agreement between the paths and native transitions.
For each currency, only its rank-one lead may contribute holding links, and
its amounts and evidence ID must agree with the published AFCE result.
Competing leads remain separate for review. The digest is carried through
as a source reference supplied by the worker.

Leave `native_manifests` empty when the worker has no manifest. Manual
holding links remain supported for other runs. The worker needs to supply
the manifest and digest before this path can run in the live integration.

## Propose Spectra roles

Call `stratum_intelligence.spectra.role_rules.propose_roles(inputs)` with the
result of `load_spectra_inputs`. Each candidate account gets a proposed role,
a confidence score, a reason and supporting transaction and AFCE evidence IDs
grouped by run and currency. Pass verified matches through `holding_links`
when available.

| Role | Evidence used by the fixture rules |
| --- | --- |
| `collector` | At least two distinct attributed senders |
| `distributor` | At least two distinct attributed recipients |
| `consolidator` | Two incoming branches have a common earlier origin |
| `pass_through` | Explicit links match at least 80% of both attributed directions, with a weighted median holding time of at most 300 seconds |
| `exit` | An ordered path of at least two transfers ends at the account with no observed outflow in that currency |
| `coordinator` | One ordered incoming and outgoing pair connects a fan-in group to a separate fan-out group |
| `bystander` | A receive-only account has at least three payers, exactly one payer with attributed activity and no attribution of its own |
| `unknown` | Evidence is missing, weak, incomplete or conflicting |

Reconvergence takes precedence over ordinary collection. Reciprocal flows,
attributed self-transfers, simultaneous collection and distribution, or rapid
forwarding combined with branching or bridging trigger abstention. The
coordinator label describes a structural position only. Bystander proposals
need exposure review.

Confidence measures rule support. For attributed roles, divide attributed
value by observed value across both directions within each run and currency.
Coverage below 50% yields `unknown`. For pass-through, cap the score at the
matched share. Bystander support uses the fraction of payers without attributed
activity. Use the lowest score across agreeing results. Disagreement or an
exhausted reconstruction budget yields `unknown` with zero confidence.
These thresholds are initial choices for synthetic fixtures. Probability
calibration requires independently labeled examples.

## Compute Aegis exposure

Use the validated Spectra result to measure the share of incoming funds
attributed to each reconstruction. For example, from the repository root
with the intelligence source directory on the Python import path:

```python
import json
from pathlib import Path

from stratum_intelligence.aegis.exposure import compute_exposure
from stratum_intelligence.spectra.pipeline import run_spectra

fixture = Path("packages/intelligence/tests/fixtures/spectra-aegis-inputs.json")
spectra = run_spectra(json.loads(fixture.read_bytes()))
for row in compute_exposure(spectra):
    print(row.account_id, row.run_id, row.currency, row.exposure_ratio)
```

Each row covers one ring account, AFCE run and observed currency in the
selected snapshot. The denominator includes all payments from other accounts,
including payers outside the ring. The numerator sums positive allocations
on those incoming transfers within one run. Both totals exclude self-transfers.
The fixture gives B 150/200, L 5/200 and M 0/225 in INR minor units.

A sender with zero inflow has an undefined ratio (`None`). Missing
reconstructions and accounts with no external activity produce no rows.
Each row retains the incoming transaction IDs, contributing allocation IDs,
run evidence IDs and budget status. A budget-exhausted run gives a partial
measurement. Participation and investigator review are separate from this ratio.

## Inspect Aegis participation indicators

Pass the same Spectra result to `compute_participation` to inspect each
exposure row with its transaction references and forwarding evidence.

```python
from stratum_intelligence.aegis.participation import compute_participation

for row in compute_participation(spectra):
    print(row.exposure.account_id, row.repeated_attributed_counterparty_count,
          row.subsequent_payment_ids, row.forwarding_ratio)
```

A repeat counterparty has at least two distinct payments in either direction
within one currency. The attributed count requires positive allocations on at
least two distinct payments in the same AFCE run. Splitting a payment across
allocations still counts as one interaction.

Subsequent payments occur strictly after the first attributed receipt.
Only verified `holding_links` supplied to `run_spectra` establish matched
forwarding. The forwarding ratio divides matched value by the row's attributed
inflow. Rapid value includes each match held for up to 300 seconds, using the
Spectra fixture threshold. With no links, the matched amounts and ratio are
unknown (`None`). With only slower matches, the rapid amount is zero.

## Compare Aegis payment history

Call `stratum_intelligence.aegis.legitimate_behavior.compute_behavior(spectra)`
with the validated Spectra result. Each row retains its participation and
exposure evidence. The review period begins at the earlier of the run's first
seed or first positively attributed transfer between different accounts.
Earlier transactions in the snapshot provide the historical comparison.
Exposure still uses the full selected snapshot.

- The returning payer share counts distinct current payers who also paid
  during the historical period. It is undefined if either period lacks payers.
- The initial merchant-like activity rule looks for at least three distinct
  historical payers across at least three UTC receipt dates. Fewer than three
  dates leave this indicator unknown. It describes a pattern for human review.
- Recurring payments require the same sender, recipient, currency and amount
  on at least three earlier dates with equal day gaps or gaps of 28–31 days.
  Each occurrence references the first matching transaction ID on its UTC
  date. Payments during review can continue an established pattern.
- `payers_outside_flow` lists current payers absent from this run's positive
  allocations in the same currency. Incomplete runs can leave links unobserved.

## Review preliminary Aegis assessments

```python
from stratum_intelligence.aegis.assessment import assess_accounts

for row in assess_accounts(spectra):
    exposure = row.exposure
    print(exposure.account_id, exposure.run_id, exposure.currency,
          exposure.exposure_ratio, row.outlook, row.review_required)
    print(row.reasons, row.uncertainties)
```

Each assessment keeps its own run and currency, Spectra role evidence,
behavior, participation, exposure and snapshot cutoff. Disagreements between
Spectra roles are flagged. Never add exposure across alternative runs.
Every outcome requires investigator review and triggers no account action.

These provisional rules are for synthetic examples. The thresholds have
no empirical calibration. Established receipts mean merchant-like history
or a recurring incoming payment that continued during review.

- `possible_bystander` requires exposure at or below 5%, established receipts,
  one current payer linked to the flow and at least two outside it. The role
  must be bystander or unknown. Repeated attributed interactions, any attributed
  outflow or a payment after the first attributed receipt rule out this label.
- `possible_participant` requires at least 50% exposure plus either a pass-through
  role with verified rapid forwarding of at least half the attributed inflow,
  or repeated attributed interactions with a collector, consolidator,
  distributor or coordinator role for the account.
- `uncertain` covers incomplete runs, missing inflow, participation indicators
  alongside established receipts, and all other inconclusive combinations.
  A missing reconstruction produces no rows.

## Export Aegis v1 review records

With the Spectra prerequisites above, run this from the repository root.

```powershell
$env:PYTHONPATH = "packages/intelligence/src"
python -m stratum_intelligence.aegis.pipeline packages/intelligence/tests/fixtures/spectra-aegis-inputs.json --evidence packages/intelligence/tests/fixtures/aegis-evidence.json
```

The `--evidence` file contains the original run's array of [v1 investigation
evidence records](../../contracts/schemas/v1/investigation/evidence.schema.json).
The fixture uses [synthetic evidence](tests/fixtures/aegis-evidence.json).
The file is optional when the assessments cite no evidence IDs.

The [expected output](tests/fixtures/aegis-assessments.json) contains one
record per assessment in run, account and currency order. In run `run-03`,
B received 150 attributed INR minor units, L received 5 and M received 0.
All three require review. A zero amount can also occur for sender-only
accounts, whose exposure ratio is undefined.

```python
from stratum_intelligence.aegis.pipeline import run_aegis
from stratum_intelligence.spectra.pipeline import run_spectra

result = run_aegis(run_spectra(payload))
records = result.bystander_assessments(evidence=evidence_records)
```

The exporter checks every record against the shared
[v1 schema](../../contracts/schemas/v1/intelligence/bystander-assessment.schema.json)
and resolves every cited evidence ID before releasing the array. The evidence
must belong to the same AFCE run, have an observation time at or before the
snapshot cutoff, and cite transactions in the graph that occurred by that time.
Unresolved citations, invalid evidence, and totals above the schema limit
cause the entire export to fail.

The v1 records carry the schema version, account ID, run ID, AFCE evidence IDs,
exposure in minor units, currency and mandatory review flag. Keep the result
with its snapshot for investigation. Use `result.assessments` for explanations,
uncertainty, exposure ratios and supporting transactions, and `result.spectra`
for the original candidate score, snapshot and reconstruction details.

### Export coded Aegis reasons (H-011)

Call `result.review_handoff(evidence=evidence_records)` or add
`--include-reasons` to the fixture command. The proposed handoff returns
`assessments` with the existing v1 records and `explanations` with coded
reasons for the same rows. Within the snapshot, join on `run_id`,
`account_id` and `currency`. Each explanation also includes the snapshot,
ring, cutoff and preliminary outlook.

Reasons and uncertainties are arrays of `{code, text}` objects. For
example, `{"code": "forwarding_unknown", "text": "No verified forwarding
links. Forwarding is unknown."}` belongs in `uncertainties`. Use codes for
logic and text for display. An empty array means no indicators were supplied
in that category. A snapshot without an assessed reconstruction returns
`{"assessments": [], "explanations": []}`. Both arrays are available only
after the same evidence validation used for the v1 assessments.

The worker can carry the explanations alongside its v1 assessments.
Backend and workstation consumers need to review the transport before
exposing reasons in the live view.

## Prepare historical snapshots for Chronos

Pass v1 transaction records from one dataset and v1 snapshot records to
`prepare_snapshots`. For a synthetic replay, generate daily snapshot records
at UTC midnight on both the first and last dates and each date between them.

```python
from datetime import date
from stratum_intelligence.chronos.snapshots import daily_snapshot_records, prepare_snapshots

schedule = daily_snapshot_records(date(2026, 1, 1), date(2026, 1, 3), prefix="lab")
windows = prepare_snapshots(payload["transactions"], schedule)
# Use [payload["snapshot"]] in place of schedule to use a supplied cutoff and IDs.
```

The default window covers seven days. Pass `window_days` to change its length.
Each window includes the cutoff and excludes the exact start time. Transactions
are ordered by UTC timestamp and then transaction ID. Scheduled dates with no
transactions still produce an empty window.

Chronos retains the supplied snapshot and graph IDs as provenance. The returned
window is an analysis view of the supplied ledger. For live replay, pass the
backend's transaction set for each cutoff so graph membership and late-arriving
records reflect what was available at that time. The synthetic replay uses
transaction event times to decide what was visible.

## Measure observed network evolution

Pass the prepared windows for one network to `compute_evolution`.

```python
from stratum_intelligence.chronos.evolution import compute_evolution

evolution = compute_evolution(windows)
for change in evolution.changes:
    print(change.current.snapshot.snapshot_id, change.account_count_change,
          change.transaction_count_change, change.value_change_by_currency_minor)
```

- Active accounts are the senders and recipients in the window. A newly seen
  account appears for the first time in the supplied history. A reactivated
  account was seen before but absent in the previous window. Inactive accounts
  were active in the previous window and are absent in the current one.
- Each observed transfer contributes once to the transaction count and its
  currency's integer total, including self-transfers. Changes are signed
  differences between adjacent windows. Overlapping windows describe activity
  at each cutoff and should be read individually.
- Directed density divides the number of distinct sender-to-recipient pairs
  between different accounts by the number of possible directed pairs. It is
  zero for fewer than two active accounts.
- The structural layer count is the number of groups in the longest directed
  chain after grouping accounts that can reach one another. An empty graph has
  zero layers. A single account or isolated cycle has one layer. This measures
  graph structure without making an inference about the path taken by funds.

`evolution.snapshots` includes the first window as a baseline. Changes start
at the second window. Each series has one window per cutoff, with original
snapshot IDs and timestamps available on the metrics.

## Add Spectra and Aegis to Chronos evolution

Pass the observed evolution and the `run_spectra` results available for each
cutoff. Chronos matches one result per snapshot in the series and checks that
the graph ID, cutoff and all observed transfers in the rolling window agree.
The original candidate score, role proposals, evidence references and Aegis
review records are available through each point's `aegis` result. Aegis uses the
full snapshot graph, including earlier transactions that inform payment history.

```python
from stratum_intelligence.chronos.intelligence import enrich_evolution

details = enrich_evolution(evolution, [earlier_spectra, later_spectra])
change = details.changes[0]
print(change.candidate_score_change, change.role_changes)
comparison = change.compare_runs(earlier_run_id, later_run_id)
for account in comparison.accounts:
    print(account.current.exposure.account_id, account.current.exposure.currency,
          account.exposure_change_minor, account.current.outlook)
```

Score and role changes require both adjacent results to have the same ring ID
or a matching Chronos continuation supplied through `continuations`.
Missing results leave observed metrics available and intelligence changes undefined.
For exposure and participation changes, select the two comparable AFCE runs
explicitly. Account comparisons use account IDs and currencies present in both
runs. Individual snapshots also retain assessments that have no matching row.
An incomplete run leaves numeric changes undefined. Rapid forwarding changes
also require a verified amount at both cutoffs.

Flow concentration is the largest account's share of attributed incoming
transfer value to candidate ring members in one run and currency. The denominator
counts transfer value and can include successive payments along a route.
A zero attributed total leaves the share undefined. Compare shares in the
same currency via `comparison.concentration_changes` and keep alternative runs
as individual results.

## Track candidate network identity in Chronos

Pass prepared windows and the corresponding v1 candidate-ring records from one
dataset. Each step retains the supplied ring IDs and scores. A network identity
is the pair of snapshot ID and ring ID where that identity began.

```python
from stratum_intelligence.chronos.lineage import track_lineage

steps = track_lineage(windows, candidate_rings)
for step in steps:
    for community in step.communities:
        print(community.ref, community.identity)
```

Chronos compares consecutive windows. The Jaccard score divides the number of
shared members by the total number of distinct members in the two communities.
A continuation must meet the provisional minimum score of 0.5 and be each
community's unique best match. If membership scores tie, the higher count of
shared internal transfers takes priority. A transfer contributes evidence when
the same observed record occurs in both windows and connects different members
of both communities. Equal-ranked matches remain unresolved.

`step.overlaps` preserves every adjacent pair that shares members and its
supporting evidence. `step.continuations` lists the pairs that inherit an
identity. Other communities start with their own references, including
communities seen after a gap in supplied candidates. Scores and identities refer
to the supplied history and can be replayed in cutoff order.

Use `step.events` to inspect inferred membership changes at the step's cutoff.
Each event names the earlier and later communities, the affected accounts and
the supporting overlap records. An overlap can reference observed transfers.

| Event | Interpretation |
| --- | --- |
| Continuation | A community inherits an identity from its best reciprocal match. |
| Expansion | A continuing community has a net increase in membership. The event lists the accounts that joined. |
| Split | At least two children each derive most of their members from one parent, and together account for most of the parent. |
| Merge | At least two parents each contribute most of their members to one child, and together account for most of the child. |
| Migration | An account leaves one continuing community and joins another continuing community. |
| Disappearance | An earlier community shares no members with any community in the next supplied candidate list. |

Splits, merges and migrations count members assigned to exactly one candidate
in each window. The provisional split and merge rule uses a strict majority.
A child continuing a different parent contributes no split branch, and a parent
continuing a different child contributes no merge branch. Branches can be
reported even below the Jaccard threshold for identity inheritance. Identity
still carries through only a unique reciprocal continuation. With no such
continuation, branches keep all evidenced parent and child references and a
current community starts its own identity.

Disappearance describes the supplied candidate lists. An empty list represents
a cutoff with no supplied candidates. Keep a missing detection result distinct
from an evaluated empty list when interpreting the events.

## Detect sustained changes in Chronos

```python
from stratum_intelligence.chronos.change_points import detect_change_points

for change in detect_change_points(evolution):
    print(change.metric, change.direction, change.evidence.first_shift.as_of,
          change.confirmed_by.as_of)
```

Chronos compares transaction counts, distinct directed counterparty pairs and
the largest number of distinct senders observed paying one recipient. Pass an
`IntelligenceEvolution` to include Spectra role shares, including the unknown
category. To also track accounts with verified rapid forwarding, supply
`runs_by_snapshot` with the comparable AFCE run ID selected for each cutoff.
The forwarding count uses verified departures within the rolling window and
stays separate by currency. A partial run or a currency with no verified
in-window links leaves that measurement unknown.

The baseline uses the median of recent per-window changes to estimate the
current trend. By default it requires three prior changes and retains up to
seven. A shift must depart from that trend by more than the largest historical
deviation and meet the larger of six median absolute deviations or an absolute
floor of three for counts and 25 percentage points for role shares. The next
comparable observation must still depart in the same direction by at least
that threshold. Missing or irregular observations interrupt comparison. Each
confirmed point retains the contributing snapshot IDs, the first shifted
window and the confirming window. These settings are provisional and can be
adjusted with `ChangePointConfig`.

### Retrospective PELT check

On five synthetic transaction-count sequences, we compared Chronos with
Ruptures 1.1.10 using the full sequence, an L2 cost, minimum segment length 2,
stride 1 and penalty 12. Indices start at zero. Ruptures returns the final
endpoint with the segment boundaries, so the sample discards it.
[Ruptures PELT guide](https://centre-borelli.github.io/ruptures-docs/user-guide/detection/pelt/)

| Counts | Chronos first shift and confirmation | PELT boundaries |
| --- | --- | --- |
| 10 repeated eight times | None | None |
| 10, 12, 14, 16, 18, 20, 22, 24 | None | 2, 5 |
| 10, 10, 10, 10, 10, 20, 20, 20 | 5 and 6 | 5 |
| 10, 10, 10, 10, 10, 20, 10, 10 | None | 4, 6 |
| 10, 10, 40, 40 | None | 2 |

```python
import numpy as np
import ruptures as rpt

counts = [10, 10, 10, 10, 10, 20, 20, 20]
boundaries = rpt.Pelt(model="l2", min_size=2, jump=1).fit(np.asarray(counts)).predict(pen=12)[:-1]
```

These results illustrate how the methods behave with the chosen settings.
Ruptures is an optional experiment dependency. The Chronos pipeline uses
the confirmed baseline and its point-in-time evidence.

## Record emergence and detection times

```python
from stratum_intelligence.chronos.emergence import estimate_emergence

result = estimate_emergence(
    ring_id, change,
    available_at=observation_availability_by_snapshot,
    detected_at=recorded_detection_time,
)
record = result.to_v1_record()
```

Chronos uses the first shifted window's cutoff as `estimated_at`. This estimate
has the precision of the snapshot schedule. The exact start of the activity
can fall within or before that window.

Provide a UTC availability time for each baseline, shifted and confirming
snapshot. For a signal derived from AFCE or Spectra, this time includes when
the relevant intelligence output became available. The latest availability
time is `evidence_ready_at`. A baseline observation can arrive after the
confirmation window. Chronos checks every supplied availability against the
corresponding cutoff before accepting a detection time.

`detected_at` comes from the detection log or an explicitly simulated decision
time in a synthetic test. With no recorded time, omit that argument to keep
the estimate and evidence availability for retrospective review. Export to
the [v1 emergence schema](../../contracts/schemas/v1/intelligence/emergence.schema.json)
requires a recorded detection at or after `evidence_ready_at`. Availability
details and the underlying change-point observations remain in the Python result.

## Replay a Chronos timeline

From the repository root with the Spectra prerequisites installed, run the
[synthetic timeline fixture](tests/fixtures/chronos-timeline-inputs.json).

```powershell
$env:PYTHONPATH = "packages/intelligence/src"
python -m stratum_intelligence.chronos.timeline packages/intelligence/tests/fixtures/chronos-timeline-inputs.json
```

The command prints a [fixture response](tests/fixtures/chronos-timeline-output.json)
containing one validated v1 timeline and a list of validated v1 emergence
records. The response object groups those records for the command. The shared
timeline includes the origin ring ID and the ordered snapshots carrying that
identity. The fixture demonstrates two community renames and a change with
evidence arriving after the confirming cutoff.

For Python callers, `run_chronos` accepts prepared snapshots and candidate
rings. Select a community by snapshot ID and ring ID with `anchor=CommunityRef(...)`.
Chronos resolves the anchor to its originating identity. The result retains
the full supplied lineage, including terminal events, and limits the exported
snapshot list to that identity. Observed metrics and alert signals include
transfers with at least one endpoint in the selected ring's membership at
that snapshot. This includes transfers to and from external counterparties.
`point.metrics.observed_transfers` contains the transfers used for those
metrics. The original snapshot windows provide graph provenance and allow
Chronos to verify the Spectra handoff.

Supply validated `SpectraResult` objects as `spectra_results` to attach account
roles and Aegis evidence. The fixture uses the optional `spectra` list of
existing Spectra input payloads. Use `runs_by_snapshot` for explicit forwarding
run selection. For emergence, supply `available_at` for the evidence in scope
and a `RecordedDetection` for each logged event. Each log entry names the
metric, dimension, confirming snapshot and recorded detection time. A replay
without detection logs can retain estimates in Python when availability is
known. The v1 response contains recorded detections, and identical timestamp
records appear once even if several signals support them.

## Measure a ring's observed structure in Genome

```python
from stratum_intelligence.genome.descriptors import compute_structural_descriptors
from stratum_intelligence.spectra.pipeline import run_spectra

spectra = run_spectra(payload)
structure = compute_structural_descriptors(spectra.inputs)
print(structure.density, structure.in_degree_histogram, structure.layer_count)
```

Genome uses the validated transactions and candidate membership at the selected
snapshot. Each distinct direction between two different members contributes one
edge across all currencies and payments. Isolated members count toward the
number of accounts. Transfers involving accounts outside the ring, self-transfers
and AFCE allocations contribute no edges.

- Density is the edge count divided by the number of possible directed edges.
  It is undefined for fewer than two members.
- The in-degree and out-degree histograms count members at each degree, starting
  at zero and ending at the largest observed degree. An empty ring has empty
  histograms. Sources and sinks have activity only in the outgoing or incoming
  direction, respectively. Branching counts members with at least two incoming
  or at least two outgoing edges.
- Genome uses the same depth calculation as Chronos. Each group of mutually
  reachable accounts counts as a single layer, and depth is the longest directed
  chain of those groups. Empty rings have zero layers.

The descriptor values depend on network structure. Account labels and input
order can change while the values stay the same. The Spectra result retains
the original ring, snapshot and transaction context for review.

## Count motifs in Genome

```python
from stratum_intelligence.genome.motifs import compute_motif_descriptors

motifs = compute_motif_descriptors(spectra.inputs)
print(motifs.fan_in_count, motifs.three_cycle_count, motifs.split_rejoin_count)
```

Motifs use the same directed edges between members as the structural descriptors.
Each occurrence can share accounts or edges with other occurrences. Additional
edges within the pattern are allowed. Counts describe the observed graph at the
snapshot, independent of transaction order or AFCE attribution.

| Motif | What contributes one occurrence |
| --- | --- |
| Fan-in | Two different senders to one recipient, with the sender pair counted once. |
| Fan-out | One sender to two different recipients, with the recipient pair counted once. |
| Chain | An ordered path of two or three directed hops through distinct accounts. |
| Cycle | A directed loop through two, three or four distinct accounts. Rotating the starting account leaves the count unchanged. Opposite directions are counted separately when they use different edges. |
| Split and rejoin | Two distinct two-hop paths from one source to one destination. The two intermediate accounts form an unordered pair. Three branches with the same endpoints give three pairs. |

An empty ring has zero occurrences. Motifs describe observed connections.
The original snapshot and its transaction records supply the evidence for review.

## Measure financial patterns in Genome

```python
from stratum_intelligence.genome.financial import compute_financial_descriptors

financial = compute_financial_descriptors(spectra.inputs)
for row in financial.observed:
    print(row.currency, row.boundary.net_retained_minor, row.incoming.largest_account_share)
for run in financial.runs:
    print(run.hypothesis.run_id, run.hypothesis.budget_exhausted, run.by_currency)
```

Genome computes one observed summary per currency and separate attributed
summaries for each AFCE run and currency. Each summary includes transfers
touching a ring member, excluding self-transfers. Transfers between members
count once in gross transfer value and contribute to both member credits and
debits. The original Spectra inputs and each run's allocations and evidence
IDs remain available on the result.

- Boundary inflow and outflow count transfers entering and leaving the ring.
  Net retention is inflow minus outflow. The retention ratio divides that
  difference by inflow and is undefined without inflow. Negative retention
  can occur when observed outflow exceeds inflow.
- Boundary balance divides the smaller of inflow and outflow by the larger.
  Both being zero leaves the ratio undefined. It describes the snapshot's
  transfer totals. Verifying conservation of funds would also require
  information such as opening balances and coverage of the full route.
- Concentration groups credits and debits separately by ring account. Each
  side reports the largest account's share and the sum of the squared shares
  (Herfindahl index). With zero total on a side, both ratios are undefined.

Run summaries describe the allocations supplied for that run, with
`budget_exhausted` available for interpreting incomplete results. A currency
with no in-scope allocation has no row for that run. An in-scope allocation
of zero can produce a zero-total row. Gross totals are expressed in integer
minor units and describe transfer legs. Successive legs may carry the same
funds. Keep alternative run totals and currencies separate.

## Measure timing patterns in Genome

```python
from stratum_intelligence.genome.timing import compute_timing_descriptors

timing = compute_timing_descriptors(spectra)
for row in timing.observed:
    print(row.currency, row.activity_span_seconds, row.burstiness)
for run in timing.runs:
    print(run.hypothesis.run_id, run.hypothesis.budget_exhausted, run.holding_by_currency)
```

Observed timing groups transfers by currency and counts each transfer touching
a ring member once, excluding self-transfers. The activity span is the time
between the first and last transfer in the snapshot. One event gives a zero
span and no interarrival gaps. Burstiness is `(σ - μ) / (σ + μ)`, where μ is the
mean gap and σ its population standard deviation. It requires at least two
gaps and a positive denominator. Equal positive gaps give −1. Simultaneous
events can produce measured zero gaps while leaving burstiness undefined.

Holding time uses the verified incoming-to-outgoing allocation links supplied
to Spectra. Genome reuses Spectra's capacity, account, currency and time-order
checks. It summarizes the link samples across ring members separately for each
AFCE run and currency. The mean and median are weighted by matched minor units.
The rapid share is the fraction of that matched volume held for at most 300
seconds. Matched volume describes link amounts across the observed legs.

A run or currency without verified links has no holding row. A verified pair
with identical timestamps records a zero-second hold. The original Spectra
result, hypothesis and samples preserve the snapshot and allocation references
for review, including whether the AFCE run stopped early.

## Summarize counterparties and roles in Genome

```python
from stratum_intelligence.genome.behavior import compute_behavioral_descriptors

behavior = compute_behavioral_descriptors(spectra)
for row in behavior.observed:
    print(row.currency, row.repeated_pair_share, row.reciprocal_pair_share)
print([(row.role, row.proportion) for row in behavior.role_mix])
```

Counterparty summaries use distinct observed payments, grouped by currency.
Each pair has at least one ring member. Internal pairs count once,
self-transfers are excluded and an external counterparty counts once even
when it interacts with several members. A repeated pair has at least two
payments in either direction. The repeated transaction share counts all
payments involving repeated pairs. Reciprocal pairs have payments in both
directions. Each AFCE run repeats the calculation using its positively
allocated payments. Several allocations on one payment count once. A run
with no positive in-scope payments has no counterparty rows.

The overall role mix uses the shared account-role vocabulary and gives each
candidate member one vote based on Spectra's snapshot proposal. Per-run mixes
use role evidence in each currency. The denominator stays the whole ring.
Members without a role in that slice count as unknown, and
`evidence_account_count` identifies how many members have a Spectra evidence
entry there. An empty ring has undefined role proportions. Original proposals,
evidence and the incomplete-run flag remain available through the result.

## Build a versioned Genome fingerprint

```python
from stratum_intelligence.genome.fingerprint import describe_fingerprint
from stratum_intelligence.genome.normalization import ReferenceFingerprint, fit_normalizer

reference = describe_fingerprint(historical_spectra, currency="INR", run_id=historical_run_id)
target = describe_fingerprint(current_spectra, currency="INR", run_id=current_run_id)
normalizer = fit_normalizer(
    [ReferenceFingerprint(reference, historical_available_at)], fit_cutoff=target.as_of
)
fingerprint = normalizer.transform(target)
```

The `genome-1` layout has 55 ordered descriptors spanning structure, motifs,
finance, timing, behaviour and roles. Structure and motif counts use the full
observed ring. Financial, timing, counterparty and role descriptors use the
explicit currency. An optional AFCE run supplies the attributed values, verified
holding summaries and scoped role shares. Without a selected complete run, those
fields stay missing. The raw fingerprint retains the selected run's completeness
flag. With a complete run, an unknown role contributes to the unknown share.

Normalization fits one currency at a time. Each reference snapshot must precede
the cutoff and its evidence must have been available by that cutoff. Supply
availability times that include the latest input used to build each reference.
For evaluation, select a reference cohort independent of the evaluation cases.
The fitted scale can be applied to snapshots at or after its cutoff.

Each descriptor is divided by its largest absolute measured reference value.
An all-zero reference column uses a scale of one. A column with no reference
measurements stays unavailable. The same scale applies to each target, with
values beyond the historical range still visible. The fingerprint records the
descriptor layout and normalization profile in its version.

The numerical vector has 110 entries. The first 55 are normalized descriptors,
with a placeholder of zero where a value is unavailable. The next 55 are
availability flags in the same order. A measured zero carries a flag of one.
The raw descriptors retain the original numeric values and explicit missing
values. Use the flags to identify measured coordinates when comparing cases.

## Compare and rank Genome fingerprints

```python
from stratum_intelligence.genome.similarity import cosine_similarity, rank_similar

comparison = cosine_similarity(query, candidate)
print(comparison.score, comparison.shared_dimensions, comparison.shared_fraction)

matches = rank_similar(
    query, historical_fingerprints, limit=5, minimum_shared=20,
    available_at=evidence_availability_by_candidate,
)
```

Pairwise cosine uses jointly available descriptor values from fingerprints with
the same currency, ordered layout and fitted scale. A measured zero
participates. If the common subset is empty or has zero norm on either side,
the score is undefined. The score ranges from −1 to 1 and the shared count
reports how much evidence was used. A high score on a small shared subset
supports a narrower comparison than the same score with broad coverage.

Ranking scans every eligible candidate with a snapshot cutoff earlier than
the query. Supply `available_at` for point-in-time evidence checks, keyed by
`(ring_id, snapshot_id, run_id)`, where `run_id` can be `None`. With that
mapping, candidates need a recorded availability time at or before the query
cutoff. With no mapping, eligibility uses snapshot cutoffs and the caller's
candidate selection. The search skips incompatible profiles and undefined
scores. Set `minimum_shared` to require more measured coordinates.

Results sort by descending score, then descending shared count, then ring,
snapshot and run IDs. Alternative runs remain individual matches. Similarity
provides ranked leads for review.

## Export Genome fingerprints for Nexus

From the repository root with the intelligence prerequisites installed, replay
the [synthetic handoff input](tests/fixtures/genome-handoff-inputs.json).

```powershell
$env:PYTHONPATH = "packages/intelligence/src"
python -m stratum_intelligence.genome.pipeline packages/intelligence/tests/fixtures/genome-handoff-inputs.json
```

The command reproduces the [handoff output](tests/fixtures/genome-handoff-output.json).
It fits a scale on two earlier calibration cases, exports and reloads four
fingerprints, then ranks the eligible historical cases. The renamed chain
matches the query on every shared descriptor. The fan-out case scores lower.
A later-arriving chain remains in the exported records and is ineligible at
the query cutoff. The enclosing response and ranked matches are local replay
output. Each entry under `fingerprints` follows the shared
[v1 fingerprint schema](../../contracts/schemas/v1/intelligence/fingerprint.schema.json).

Python consumers can export a normalized fingerprint and reconstruct its
comparison values with the fitted profile and trusted snapshot context.

```python
from stratum_intelligence.genome.pipeline import fingerprint_record, load_fingerprint
from stratum_intelligence.genome.similarity import cosine_similarity

record = fingerprint_record(fingerprint, profile=normalizer)
decoded = load_fingerprint(
    record, profile=normalizer, as_of=snapshot_cutoff, run_id=selected_run_id,
)
comparison = cosine_similarity(decoded, another_fingerprint)
```

The v1 record carries the ring ID, snapshot ID, descriptor version and vector.
Keep the matching normalization profile, snapshot cutoff, selected run and
evidence availability with the record in the consuming service. The profile
supplies the currency, descriptor order and fitted scales. The decoder checks
the exact Genome layout, finite values, availability flags and missing-value
placeholders, then restores only the measured normalized coordinates.
`run_genome_handoff` retains the Python profile and availability map for
downstream comparison. Its v1 batch accepts one selected fingerprint per ring
and snapshot because the record has no AFCE run field.

### Export descriptor metadata for the Genome view (H-014)

Call `descriptor_metadata(handoff.profile)` from
`stratum_intelligence.genome.pipeline`, or add `--include-metadata` to the
Genome fixture command. This adds a sibling `descriptor_metadata` object
to the fixture response. The proposed handoff identifies the exact fitted
`descriptor_version` and its currency. `features` contains 55 descriptor
entries followed by their 55 availability flags in vector order.

Each descriptor entry contains `name`, `kind`, `unit`, `raw_unit`, `scale`,
`min` and `max`. For example, `density` with a fitted scale of `0.5` has raw
unit `ratio`, normalized unit `normalized`, and bounds `0` and `2`. Bounds
are in the encoded vector's units. A null bound means no bound is supplied,
and a null scale means the fitted profile could not measure that descriptor.
The matching `density_available` position has unit `flag` and range `0` to
`1`. A zero flag marks a missing observation even when the value slot is zero.

The API and workstation can join this metadata by exact descriptor version.
For an unknown version or a feature count that differs from the vector length,
the workstation should leave positions unlabelled. The fixture handoff is
ready for consumer review before adding a shared transport schema.

## Map observed transfers between rings in Nexus

```python
from stratum_intelligence.nexus.network_links import build_observed_links

observed = build_observed_links(
    snapshot=snapshot, graph=graph, candidate_rings=rings, transactions=transactions,
)
for link in observed.links:
    print(link.source_ring_id, link.target_ring_id, link.transaction_ids,
          link.value_by_currency_minor)
```

Use v1 records for one snapshot and its graph. The graph transaction list
defines which payments are observable, and its cutoff must be at or before
the snapshot cutoff. A directed link requires a listed payment whose sender
and recipient each belong to exactly one candidate ring and whose rings
differ. Transfers within one ring, self-transfers and payments involving
accounts outside all candidate rings contribute no links.

When both endpoints are in candidate rings but a payment has multiple possible
ring assignments, `ambiguous_transfers` keeps the original payment and the two
membership lists. Those payments contribute no directed totals. Each direct
link retains the original transactions in time and transaction ID order,
including their currency, timestamp and dataset. Opposite directions have
their own links, and each currency has a separate integer total.

## Find shared evidence between rings in Nexus

```python
from stratum_intelligence.nexus.shared_entities import build_shared_links

links = build_shared_links(
    observed, identifier_associations=verified_associations,
    requests=afce_requests, evidence=evidence_records,
)
for link in links:
    print(link.source_ring_id, link.target_ring_id, link.shared_account_ids)
```

Each link represents an unordered pair of rings in the same snapshot. It keeps
three types of support with their own provenance.

- Shared membership comes from candidate rings that contain the same account.
- Identifier matches require verified associations for distinct accounts on
  the two sides. Nexus compares opaque values within the same kind and issuer
  namespace. This baseline accepts device, contact and payment-endpoint
  associations. It uses verification times and evidence IDs supplied by the
  upstream verifier. Unverified associations, branch and postal-code records,
  and verifications after the snapshot cutoff contribute no matches.
- Shared transaction evidence requires two rings to cite the same transaction
  in the selected graph. Nexus joins v1 evidence records to their rings through
  their AFCE requests. The link retains the original transaction, evidence IDs
  and run IDs for each side. Evidence after the snapshot cutoff contributes no
  links. Evidence dated before its cited transaction is rejected.

These links describe shared references for investigator review. Transfer
directions and totals remain available on the observed network.

## Build historical similarity leads in Nexus

```python
from stratum_intelligence.nexus.similarity_leads import build_similarity_leads

leads = build_similarity_leads(
    handoff.query, handoff.candidates, available_at=handoff.available_at,
    minimum_shared=20, limit=5,
)
for lead in leads:
    print(lead.target_ring_id, lead.score, lead.shared_fraction)
```

Nexus accepts normalized fingerprints and decoded Genome v1 records. It uses
Genome's exact cosine search on shared measured descriptors. Candidates must
be from another ring, have an earlier snapshot, share the fitted profile and
currency, and have evidence available by the query snapshot cutoff. Supply
the availability map keyed by `(ring_id, snapshot_id, run_id)`. The result
retains the source fingerprint's own availability time, which can follow its
snapshot cutoff in a retrospective comparison.

Each lead keeps both fingerprint references, the cosine score, the names of
the shared descriptors, and the coverage of the full layout. Separate AFCE
runs stay separate leads. Use `minimum_shared` and the optional
`minimum_score` to narrow results for the review in scope. Nexus reports
these leads with kind `similarity`, alongside independent observed and shared
evidence in the Python interface.

## Assemble the Nexus graph

```python
from stratum_intelligence.nexus.operation_graph import RingRef, build_operation_graph

graph = build_operation_graph(observed, shared_links=links, similarity_leads=leads)
ref = RingRef(observed.snapshot_id, ring_id)
print(graph.neighbors(ref, kind="observed_transfer", direction="outgoing"))
```

Nodes are keyed by snapshot ID and ring ID. The graph keeps all current
candidate rings and their original membership and scores, including isolated
rings. Similarity targets from earlier snapshots are reference nodes. Their
membership and score are unavailable in this graph.

Observed edges follow the payment direction. Shared evidence edges are
undirected and belong to the selected snapshot and graph. Similarity edges
point from the query to the earlier case. Every edge retains its original
evidence, and multiple evidence types can connect the same two rings. Distinct
AFCE runs or fingerprint profiles keep their own similarity edges. Neighbor
lookups select one evidence type at a time.

The graph defaults to review at the selected snapshot cutoff. Set
`review_at` to a later time to include a query fingerprint that became
available after its snapshot. Historical candidate evidence still needs to
meet the query's snapshot cutoff. The original observed network retains
payments with ambiguous ring assignments for review.

## Group rings into candidate operations in Nexus

```python
from stratum_intelligence.nexus.operations import find_candidate_operations

for candidate in find_candidate_operations(graph):
    print(candidate.operation_id, candidate.ring_ids)
    print(candidate.transaction_ids, candidate.evidence_ids)
```

Nexus groups current rings into connected components of at least two rings.
A recorded transfer between resolved rings or shared evidence can connect
two members. Transfers connect components in either direction while retaining
their original direction in `supporting_edges`. Each candidate adds historical
leads from its members to `similarity_context`. Isolated rings and historical
references stay outside candidate membership.

The operation ID is stable for the same snapshot and set of members.
`transaction_ids` contains the IDs of underlying payments. `evidence_ids`
contains existing evidence references from verified identifier associations
and shared transaction citations. A transfer or shared membership can support
a group without a separate evidence record. Use the candidates as review leads.

A single supported connection can join two dense groups. The planted test
uses two triangles of current rings, with and without a single transfer
between them. Pairwise precision measures the fraction of proposed same-group
pairs that were planted together. Pairwise recall measures the fraction of
planted same-group pairs recovered.

| Synthetic graph | Connected components precision / recall | Offline Leiden precision / recall |
| --- | --- | --- |
| Two disconnected triangles | 1.00 / 1.00 | 1.00 / 1.00 |
| Two triangles joined by one transfer | 0.40 / 1.00 | 1.00 / 1.00 |

The comparison used an unweighted, undirected graph and the modularity
objective with two iterations and random seed 17.
Nexus uses connected components in the package. The comparison ran offline
with [python-igraph 0.11.9](https://python.igraph.org/en/0.11.9/api/igraph.Graph.html#community_leiden).

## Review bridge rings and common endpoints in Nexus

```python
from stratum_intelligence.nexus.connections import analyze_nexus_connections

connections = analyze_nexus_connections(graph)
for bridge in connections.bridge_rings:
    print(bridge.ring.ring_id, bridge.groups_after_removal)
for endpoint in connections.common_account_endpoints:
    print(endpoint.account_id, endpoint.ring_refs)
```

A bridge ring is one whose removal would split its own connected component.
Nexus uses the same observed transfers and shared evidence as candidate
grouping. It checks connectivity in either direction and retains the original
incident links, including payment direction, in `supporting_edges`.

A common account endpoint sends or receives recorded payments involving at
least two distinct counterparty rings. It can be inside or outside the ring
memberships. Nexus uses payments from the selected snapshot graph and skips
payments within one ring or with an account assigned to multiple rings. Each
contact retains the original payment and its direction relative to the
endpoint. Receiving and sending payments through the same account can make it
a common endpoint. Any inference about the movement of funds needs separate
evidence.

`verified_payment_endpoints` reports opaque payment identifiers independently
of account IDs. Each result preserves the issuer namespace and both sides'
verified associations from shared evidence. Common endpoints can include
shared services. Review the evidence and account context before drawing a
conclusion about the rings.

## Compare HNSW with exact Nexus retrieval

From the repository root in PowerShell, run the optional benchmark in a
Python environment with the benchmark dependencies installed.

```powershell
$env:PYTHONPATH = "packages/intelligence/src"
python -m pip install -r packages/intelligence/requirements.txt "faiss-cpu==1.13.2" "numpy==2.4.6"
python -B packages/intelligence/benchmarks/nexus_hnsw.py
```

The benchmark compares exhaustive Nexus retrieval against Faiss flat and
HNSW shortlists. Each scenario uses 4,096 synthetic historical fingerprints
and 32 queries with the ordered Genome layout, seeded with 77. One scenario
has complete vectors. The other masks each descriptor with 35% probability.

Both Faiss indexes use inner product on unit-normalized vectors with missing
descriptors filled with zeros. Flat search measures the effect of that fixed
representation. HNSW searches the same representation approximately. Both
shortlists pass through Nexus for exact shared-descriptor cosine scores, the
16-descriptor minimum, and historical eligibility checks. The fixture builds
the index from a single compatible archive available at the query cutoff. A
separate check puts future, late, unavailable, same-ring, incompatible, and
low-coverage candidates through the reranker. See the [Faiss index and metric
documentation](https://github.com/facebookresearch/faiss/wiki/MetricType-and-distances).

The benchmark reports recall@10 as the fraction of the exact top ten leads
recovered, plus the minimum across queries and the number of short results.
Each shortlist latency includes query projection, retrieval, and exact
reranking. Timings use one Faiss thread and report index build time separately.

This Windows run used Python 3.11.9 and had 55 descriptors per fingerprint.

| Descriptors | Shortlist | HNSW `efSearch` | Flat mean recall@10 | HNSW mean recall@10 | Flat median (ms) | HNSW median (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Complete | 10 | 24 | 100.00% | 99.06% | 1.73 | 1.87 |
| Complete | 40 | 64 | 100.00% | 100.00% | 6.10 | 6.60 |
| Complete | 160 | 192 | 100.00% | 100.00% | 22.27 | 23.12 |
| 35% masking probability | 10 | 24 | 35.63% | 35.94% | 1.28 | 1.34 |
| 35% masking probability | 40 | 64 | 68.13% | 68.13% | 4.57 | 4.64 |
| 35% masking probability | 160 | 192 | 97.81% | 97.81% | 17.44 | 17.88 |

The exact Nexus search took a median of 553.19 ms for complete fingerprints
and 431.66 ms for masked fingerprints. HNSW index construction took 248–334 ms
after projection. Both indexes recovered seven of the ten exact leads for the
weakest masked query at shortlist size 160. The similar recalls for both
indexes suggest that the fixed representation explains most of the loss on
this fixture. Nexus uses exact search for live retrieval.

## Export Nexus v1 records and replay a snapshot

The worker can call `run_nexus_handoff` with its frozen v1 snapshot and graph,
candidate rings, and observed transactions. Include the matching AFCE requests
and investigation evidence when available. Identifier associations and
validated historical similarity leads are optional.

```python
from stratum_intelligence.nexus.pipeline import run_nexus_handoff

handoff = run_nexus_handoff(
    snapshot=snapshot,
    graph=graph_record,
    candidate_rings=candidate_rings,
    transactions=transactions,
    requests=afce_requests,
    evidence=afce_evidence,
)
operations = handoff.operation_records()
```

Pass the complete set of candidate rings for that snapshot. Evidence must cite
an AFCE run from the supplied requests and transactions from the selected graph.
Shared evidence observed after the snapshot cutoff cannot support a group, even
when `review_at` is later. A snapshot with only similarity leads returns an empty
operation list. The synthetic replay below includes two operation candidates
and demonstrates both support with existing evidence IDs and support from
shared membership alone.

The worker supplies the enclosing dataset, snapshot, run and currency context
when persisting these records for `/operations`. The v1 records hold the
operation ID, member ring IDs and existing evidence IDs. The handoff retains the
underlying transfer IDs, directions and shared evidence with its run provenance
for review. Worker persistence and API consumption use that handoff separately.

Pass a built graph to `build_nexus_handoff` to obtain the validated network-link
and candidate-operation records. The handoff also exposes the graph, candidate
evidence, bridge rings, and common endpoints for review.

```python
from stratum_intelligence.nexus.pipeline import build_nexus_handoff

handoff = build_nexus_handoff(graph)
links = handoff.network_link_records()
operations = handoff.operation_records()
```

The v1 link records use `observed_transfer`, `shared_identifier`, and
`similarity`. A verified shared identifier carries its original association
evidence IDs. Shared membership and shared transaction citations remain in the
review graph. Those citations can also contribute existing evidence IDs to a
candidate operation. A raw transaction ID stays on the underlying transfer.
For v1 links without a separate evidence reference, `evidence_ids` is empty.

A v1 link identifies its endpoints by ring ID. Several historical matches to
the same ring produce one v1 similarity record. The review graph preserves
each match's snapshot, AFCE run, descriptor coverage, and score. Similarity
links are leads for human review.

From the repository root, replay the synthetic Nexus fixture in PowerShell.

```powershell
$env:PYTHONPATH = "packages/intelligence/src"
python -B -m stratum_intelligence.nexus.pipeline packages/intelligence/tests/fixtures/nexus-handoff-inputs.json
```

The replay prints the validated records and a local `review` section with the
original edge evidence, ambiguous transfers, and connection analysis. The
[fixture](tests/fixtures/nexus-handoff-inputs.json) uses compact normalized
fingerprint vectors and explicit availability timestamps. The tests verify
byte-for-byte replay after input reordering and check integration with the
existing Genome v1 handoff.
