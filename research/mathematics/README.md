# STRATUM native reconstruction design

Aradhya · M0 · `feature/aradhya-algorithms-and-systems` · proposed for review against
[v1](../../contracts/COMPATIBILITY.md). This design covers the native engine.
The examples are synthetic acceptance criteria. No benchmark or detection
claim follows from them.

## First handoff

Use the [minimal ledger](../../contracts/fixtures/minimal/transactions.json)
with [request R1](../../contracts/examples/requests/afce-request.json).
For a local test, bind S1 to a graph containing A, B, C and both events at
10:05 UTC on 2026-01-01. The repository supplies neither a snapshot manifest
nor a candidate C1 for this join. Shrikar must supply the real binding.

TX-01 carries 10,000,000 INR minor units from A to B. Five minutes later
TX-02 carries 9,000,000 from B to C. At a 300-second inclusive window the
two-event path has capacity 9,000,000. Sending that much leaves 1,000,000
and 0 respectively. At 299 seconds there is no eligible continuation.
Residuals have unknown purpose. An attribution is a possible explanation.

| Milestone and task | Owned locations | Acceptance before advancing |
| --- | --- | --- |
| A1 · M1 ledger | crates/stratum-{core,data,graph} | Frozen snapshot, directed parallel events, checked minor units, tied order, fixture parsing |
| A2 · M2 allocation | crates/stratum-flow | Atomic path commits, split and merge checks, rollback on failure |
| A2 · M2 oracle | packages/reference | Independent enumeration and bounded integer solution |
| A3 · M3 exact search | crates/stratum-afce | Match oracle objectives, verify every bound on tiny cases |
| A3 · M4 budgeted search | crates/stratum-afce | Replay state limits and return only complete feasible incumbents |
| A4 · M5 bindings | crates/stratum-python and stratum-cli | Worker resolves every returned ID against its pinned snapshot |

Later tasks separate Prism overlays, any requested simulator acceleration,
benchmarks/ and experiments/ablations/afce/. Keep root build settings,
lockfiles, schemas and integration tests in coordinated reviews.

## Frozen inputs and search

Index incoming and outgoing event IDs separately by account and UTC instant.
Binary search the window, then check adjacency, currency, and known order.
A tie requires strictly increasing comparable source sequence numbers.
IDs only stabilize iteration. Reject conflicting duplicates and future
events. Allow later visits to an account. Never repeat an event.
Another designated seed can be a terminal event only. Its capacity is
shared between incoming terminations and paths starting there. Rebuild
the eligible universe when the original seed set changes. Prism only
removes paths from the original universe.

For one snapshot and currency freeze distinct seed events S, maximum event
count D, consecutive gap limit Δ, total horizon H, cutoff, and score version.
Enumerate every path of 2 through D events starting in S within both limits.
Crossing a candidate boundary is allowed. Define B as the sum of seed
capacities. Reject empty or unresolved seeds before normalization.

For each eligible path p choose an integer f[p] >= 0. Every event e must
satisfy sum(f[p] for p containing e) <= capacity[e]. A path carries the
same amount throughout. Debit all its events together. Count its source
amount once. Alternative hypotheses have separate ledgers.

Proposed first objective for Δ > 0 uses temporal utility alone,
q = 1 - elapsed / ((event_count - 1) * Δ). Round half up to Q = 10,000
units per whole score using exact ratios. Freeze any later risk or evidence
weights before enumeration. Maximize N = sum(f[p] * q_int[p]) with checked
wide integers. Display N / (Q * B). This utility is uncalibrated.

    queue <- root(next=0, residual=capacities, choices=[], N=0)
    while queue has work and state budget permits:
        pop greatest upper bound, then greatest numerator, then earliest insertion
        consider committed paths with remaining decisions set to zero
        skip if bound < best numerator or no paths remain
        if remaining rewards are zero, finish with a feasible witness
        let c be the maximum undecided amount on the next path
        if c > 0 enqueue a sibling with the same cursor capped at c - 1
        enqueue child with c committed, updated N and next index advanced

Every feasible vector has a branch because all debits are nonnegative.
Every additional unit consumes at least one residual seed unit and earns
at most Q. Thus N + Q times the sum of residual seed capacities bounds
all descendants, including when one seed is downstream of another.
This assumes irrevocable decisions, fixed rewards and denominator.
Keep equal bounds for ties. Residuals alone lose path identity and future
choices. Sampling amounts or limiting the beam forfeits exactness. Count
popped states, track pending work and distinguish a budget stop from a
proof of completion. A path-count guard limits enumeration per currency.
The state budget bounds queue pops. There is no separate byte limit.

M3 sorts paths by decreasing integer reward, breaking ties by ordered IDs.
Replace Q in the residual bound by the highest remaining reward. A second
bound sums each remaining path's reward times its current bottleneck,
respecting the cursor cap but allowing paths to reuse the same capacity.
This relaxation can only increase the achievable reward. Add N to the
smaller bound. The queue keeps equal bounds and returns the first nonempty
optimal witness. For a zero-reward suffix every completion ties, so a single
feasible completion suffices. The proof covers one optimum per currency.

## Independent checks

Generate paths again from raw rows using independent joins. For tiny
inputs enumerate integer vectors without pruning. For larger bounded
cases use an integer solver with binary event-path incidence matrix A,
constraints A f <= capacity and the same integer rewards. Check coefficient
ranges first. Compare feasibility and numerator against proven optima,
allowing multiple witnesses. Record timeout, feasible incumbent, optimal,
infeasible and errors separately. Zero is always feasible in this model.

* Split a seed of 10 across three branches capped at 6, 7, 5 with rewards
  9000, 7000, 2000. The best vector (6,4,0) yields 82000 by filling in
  descending reward order. Reject (6,7,0).
* Merge two paths carrying 4 and 3 into a common exit of 6. Reject the
  second commit without changing any residual. Accept 4 and 2.
* Replay permutations, unknown ties, conflicting IDs, currency mismatch,
  late observations and exclusions. Compare baseline bytes before and after
  Prism. Excluding B in the minimal ledger removes both events from view.

## Pending agreements

| Reviewer | Missing information or decision | Safe behavior with v1 |
| --- | --- | --- |
| Shrikar | Dataset binding, observation cutoff, sequence scope and snapshot digest | Use a local fixture context. Exclude unknown ties and avoid historical availability claims. |
| Harsh and Shrikar | Candidate has no seeds. Freeze selection policy and model cutoff. | Join ring and snapshot IDs, resolve explicit request seeds. Reject missing TX-99. |
| Mayur and Shrikar | Allocation rows lack hypothesis and path grouping | Keep separate internal witnesses. Withhold ambiguous totals and holding times. Keep simulation truth out of inference. |
| Sameera and Shrikar | Aggregate metrics lack trace steps. Prism references lack deltas. | Show resolved evidence only. Do not animate inferred steps or invent impact. |
| Samruddhi | Confirm evidence and reproducibility fields | Supply run, snapshot, build, limits, seed, stop reason and measured checks with limitations. |

For a future companion mapping, a valid local example groups R1/H1/P1
with ordered TX-01, TX-02 and 9,000,000 units. Reversing those IDs or
assigning 9,000,001 fails. Require allocation and evidence references to
resolve within the run. Negotiate a separate version with affected owners,
retain old examples and leave legacy ungrouped rows ambiguous. Never add
these keys to closed v1 objects.

Compare greedy, beam, fixed-depth, uniform and exact-small runs on frozen
workloads under matched limits. Record build, hardware, repetitions, seed,
preprocessing, latency distribution, peak memory, states and objective gap
versus proven optima. Measure attribution recovery only with withheld truth.
Separate it from ring and account metrics. Ablate ordering and safe pruning
individually and verify exact objectives remain invariant.
