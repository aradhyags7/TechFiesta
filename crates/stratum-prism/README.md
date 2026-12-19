# Prism comparison semantics

Prism asks how a reconstruction changes when the model cannot use selected
accounts. It makes no prediction about rerouting, future losses or the
outcome of a real account action.

1. Validate one v1 scenario against a pinned AFCE run. The worker adapter
   checks the snapshot and ledger digest, replays the original policy, and
   compares the response except elapsed time. The scenario identity hashes
   the baseline manifest digest, original run ID, scenario ID and sorted
   exclusions. Repeated inputs yield the same simulated run ID.
2. Collect every event touching an excluded source or destination. Remove
   those seeds and all paths containing those events from the frozen model.
   Eligibility depends on individual paths, so every surviving path retains
   its reward. The ledger and its indices remain untouched.
3. Keep each currency's denominator at 10,000 times its original seed
   capacity. The request retains the original seeds for provenance.
   `eligible_seed_ids` lists the remaining sources. A partition with no
   seeds has objective zero and consumes no states.
4. Apply the baseline policy with a fresh budget of the same size. Compare
   only the first verified witness per currency. Identify paths by ordered
   transaction IDs. Affected accounts include all exclusions plus endpoints
   of paths with changed membership or amount. Unrelated excluded accounts
   still appear in the result. Alternatives are never summed.

All deltas use baseline minus simulated. Divide `objective_delta_numerator`
by `denominator` for the normalized utility change. Source amounts count
each path once in integer minor units. Wide integers are decimal strings.
The best exact objective cannot increase because every simulated feasible
allocation is feasible in the original problem. Approximate comparisons
can have negative deltas. Inspect `certified_comparison`, both stop reasons,
and partition counters before interpreting differences. A partition marked
`not_explored` or `no_witness` has no selected allocation. A zero incumbent
alone cannot establish that no transfer was possible.
