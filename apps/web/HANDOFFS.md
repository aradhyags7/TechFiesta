# Workstation handoffs

Contract gaps that block or limit the workstation. Each entry is a request to the owner, not a schema change. Changes to `contracts/` go through their own reviewed PR.

## H-001: link a case to its AFCE run

- **Owner:** Shrikar (backend APIs), with Aradhya, whose engine produces the runs
- **Status:** open
- **Schema:** `contracts/schemas/v1/investigation/case.schema.json`

**Problem.** `investigation/case` has no `run_id`, and it does not allow extra fields, so the API cannot say which AFCE run a case is based on. The workstation needs the run to load attributed amounts, search metrics and bystander assessments.

**What we need.** An optional `run_id` (non-empty string) on `investigation/case`, naming the run the case is currently based on. If a case can have several runs, please tell us how to pick the current one.

`contracts/COMPATIBILITY.md` says a new optional field needs a coordinated minor version, so `1.1.0` in these examples is only a suggestion.

Valid example:

```json
{
  "schema_version": "1.1.0",
  "case_id": "CASE-001",
  "ring_ids": ["C1"],
  "evidence_ids": ["EV-001", "EV-002"],
  "status": "open",
  "run_id": "R-001"
}
```

Missing-data example (also valid: no run has finished, so the field is left out):

```json
{
  "schema_version": "1.1.0",
  "case_id": "CASE-003",
  "ring_ids": ["C3"],
  "evidence_ids": [],
  "status": "triage"
}
```

Invalid example (an empty string is not a run ID):

```json
{
  "schema_version": "1.1.0",
  "case_id": "CASE-004",
  "ring_ids": ["C4"],
  "evidence_ids": [],
  "status": "triage",
  "run_id": ""
}
```

**Until then.** `src/api/queries/caseContext.ts` reads the runs from the case's evidence and uses the one on the newest snapshot. During a replay it uses the newest one whose snapshot the replay has reached. If the evidence names no run, or two runs share that snapshot, the run shows as "Unavailable".

## H-002: event stream format and connection status

- **Owner:** Shrikar (replay transport)
- **Status:** open
- **Contract:** `contracts/events/README.md`

**Problem.** The README lists the channels and envelope fields, but there is no JSON Schema, no chosen transport (WebSocket or SSE) and no way to learn that a stream is lost. The workstation has a "disconnected" state ready, but only a real stream can trigger it.

**What we need.**

1. A JSON Schema for the event envelope.
2. The transport, and how the client starts, seeks and resumes a stream.
3. A stream generation number on each message. The README says a seek starts a new generation, but no field carries it, so late events from before a seek cannot be recognised.
4. A heartbeat, with the interval after which the client should treat the stream as lost.
5. How the client loads the state at a snapshot when it seeks (transfers, ring records and roles up to its `as_of`), and an acknowledgement that the stream has resumed in the new generation. `contracts/interfaces/backend-to-frontend.md` says to "replace the snapshot before resuming", but no route or message does it.
6. Whether the stream marks the end of a replay, or a snapshot time passing with no transfer. Without it the client cannot move its clock to the last snapshot unless it does so on its own.

`generation` below is a suggested field name.

Valid example:

```json
{
  "event_id": "evt-TX-0003",
  "schema_version": "1.0.0",
  "subject": "transactions.ingested",
  "occurred_at": "2026-01-01T10:00:00Z",
  "run_id": "R-001",
  "generation": 4,
  "payload": {
    "schema_version": "1.0.0",
    "transaction_id": "TX-0003",
    "source_account_id": "A",
    "destination_account_id": "B",
    "amount_minor": 50000000,
    "currency": "INR",
    "timestamp": "2026-01-01T10:00:00Z",
    "dataset_id": "synthetic-demo-01"
  }
}
```

Missing-data example (invalid: without `event_id` we cannot remove duplicates, so the client must reject it):

```json
{
  "schema_version": "1.0.0",
  "subject": "transactions.ingested",
  "occurred_at": "2026-01-01T10:00:00Z",
  "run_id": "R-001",
  "generation": 4,
  "payload": {}
}
```

**Until then.** The fixture replay in `src/visualization/simulation/fixtureReplay.ts` stands in for the stream. Every seek follows one order (`src/hooks/useSeek.ts`): pause, start a new generation, load the snapshot through the data source, reset what was derived from the old time, and resume only if it was playing. After the last transfer the fixture's clock runs on to the last snapshot with no event, then the replay ends.

## H-003: activity totals from the backend

- **Owner:** Shrikar (backend APIs)
- **Status:** open

**Problem.** Live Intelligence counts transactions in the browser, so it only covers events that have been loaded. The charts are labelled "display-only (loaded events)" for that reason.

**What we need.** Transaction counts per time bucket for a dataset, up to a given time. All field names below are suggestions.

Valid example:

```json
{
  "schema_version": "1.0.0",
  "dataset_id": "synthetic-demo-01",
  "as_of": "2026-01-01T11:00:00Z",
  "bucket_seconds": 60,
  "buckets": [
    { "start": "2026-01-01T10:00:00Z", "transaction_count": 1 },
    { "start": "2026-01-01T10:01:00Z", "transaction_count": 0 }
  ]
}
```

Missing-data example (valid: the 10:01 bucket has not been processed, so it is left out rather than sent as 0):

```json
{
  "schema_version": "1.0.0",
  "dataset_id": "synthetic-demo-01",
  "as_of": "2026-01-01T11:00:00Z",
  "bucket_seconds": 60,
  "buckets": [
    { "start": "2026-01-01T10:00:00Z", "transaction_count": 1 }
  ]
}
```

## H-004: earlier risk scores for replay

- **Owner:** Shrikar (backend APIs), with Harsh, whose models produce the scores
- **Status:** open
- **Schema:** `contracts/schemas/v1/ml/risk-score.schema.json` (no change needed)

**Problem.** A replay must not show a score dated after its cursor. If the API returns only the newest score for each account, every account stays unscored for most of the replay. The contract has `as_of`, but nothing says whether earlier scores are kept or returned.

**What we need.** Either every score up to a given time, or the latest score per account as of a given time.

Valid example (two scores for one account; at 10:20 the workstation shows 0.55):

```json
[
  { "schema_version": "1.0.0", "score_id": "SYN-RS-B-1015", "account_id": "B", "score": 0.55, "model_version": "synthetic-fixture-0", "as_of": "2026-01-01T10:15:00Z" },
  { "schema_version": "1.0.0", "score_id": "SYN-RS-B-1040", "account_id": "B", "score": 0.78, "model_version": "synthetic-fixture-0", "as_of": "2026-01-01T10:40:00Z" }
]
```

Missing-data example (valid: nothing was scored by then, so the list is empty rather than holding a score of 0):

```json
[]
```

**Until then.** The demo fixture carries hand-picked synthetic scores at 10:15, 10:40, 10:55 and 11:00.

## H-005: feedback decisions and the reviewer's identity

- **Owner:** Shrikar (backend APIs). Harsh's `packages/ml/integration-handoff.md` also asks for this to be settled.
- **Status:** open
- **Schema:** `contracts/schemas/v1/investigation/feedback.schema.json`

**Problem.** `decision` accepts any text, so the workstation cannot know which decisions the backend supports or what each one does to the case status. `reviewer_id` is required, but nothing says where it comes from, so a reviewer can type any ID.

**What we need.**

1. The list of allowed decisions, what each means, and which case status follows.
2. Where `reviewer_id` comes from. Taking it from the signed-in session on the server would be safest.
3. Confirmation that a decision never blocks, freezes or changes an account.

Valid example (`clear` is one of the two values in the ML handoff notes):

```json
{
  "schema_version": "1.0.0",
  "case_id": "CASE-002",
  "decision": "clear",
  "reviewed_at": "2026-01-01T11:20:00Z",
  "reviewer_id": "reviewer-demo"
}
```

Missing-data example (invalid: without `reviewer_id` the decision cannot be audited, so the API must reject it):

```json
{
  "schema_version": "1.0.0",
  "case_id": "CASE-002",
  "decision": "clear",
  "reviewed_at": "2026-01-01T11:20:00Z"
}
```

**Until then.** The form offers only `approve` and `clear`, labelled as reviewer decisions with no account action. The reviewer types an ID, which stays in memory and never goes into the URL. In the demo the acknowledgement is marked synthetic, because nothing is saved.

## H-006: case list and case history

- **Owner:** Shrikar (backend APIs)
- **Status:** open
- **Contract:** `contracts/api/README.md`

**Problem.** The planned routes return one case by ID. The case queue needs a list, and reviewers need to see earlier decisions on a case. Only the audit event for a decision just submitted can be shown today.

**What we need.**

1. A paged list of `investigation/case`, with a stated order.
2. The `investigation/audit-event` records of a case, oldest first.

Valid example of a page (`items` and `next_cursor` are suggested names):

```json
{
  "schema_version": "1.0.0",
  "items": [
    { "schema_version": "1.0.0", "case_id": "CASE-001", "ring_ids": ["SYN-C1"], "evidence_ids": ["EV-001"], "status": "open" }
  ],
  "next_cursor": "opaque-value"
}
```

Missing-data example (valid: the last page has no `next_cursor`, and an empty queue has no items):

```json
{ "schema_version": "1.0.0", "items": [] }
```

**Until then.** The queue shows the cases in the fixture and states how many are loaded. There is no history view.

## H-007: AFCE search trace events

- **Owner:** Aradhya (AFCE engine) and Shrikar (event transport)
- **Status:** open
- **Contract:** `contracts/events/README.md` plans four channels; none carries search steps

**Problem.** The AFCE view can show a run's result and its totals (`explored`, `pruned`, `elapsed_ms`), but not how the search got there. A step-by-step animation would need events from the engine, and none exist. The view does not animate the search, and it will not fake one.

**What we need.**

1. A channel for search steps, named by you, using the envelope the README already sets out (`event_id`, `schema_version`, `subject`, `occurred_at`, `run_id`, `payload`).
2. A payload schema: a step number that only goes up, what happened (for example explored, pruned or accepted) and the transfer or state it is about.
3. How they are delivered (with the replay stream from H-002, or fetched after the run), and whether a run can have too many to send.

Valid example (the payload fields are suggestions):

```json
{
  "event_id": "EVT-000412",
  "schema_version": "1.0.0",
  "subject": "R-001",
  "occurred_at": "2026-01-01T11:00:00Z",
  "run_id": "R-001",
  "payload": { "step": 41, "action": "pruned", "transaction_id": "TX-0008", "reason": "budget" }
}
```

Missing-data example (valid: a step about a state with no single transfer leaves `transaction_id` out):

```json
{
  "event_id": "EVT-000413",
  "schema_version": "1.0.0",
  "subject": "R-001",
  "occurred_at": "2026-01-01T11:00:00Z",
  "run_id": "R-001",
  "payload": { "step": 42, "action": "explored" }
}
```

**Until then.** The view says that there is no step-by-step search replay and why.

## H-008: alternative hypotheses in AFCE allocations

- **Owner:** Aradhya (AFCE engine)
- **Status:** open
- **Schema:** `contracts/schemas/v1/engine/flow-allocation.schema.json`

**Problem.** `contracts/interfaces/engine-to-intelligence.md` says to keep alternative hypotheses apart and never add up overlapping attributed amounts, but `flow-allocation` has no field that says which hypothesis an allocation belongs to. When two allocations of one run name the same transfer, the workstation cannot tell parts of one hypothesis from two alternatives. It also cannot tell which allocation feeds which, so the flow diagram can only join transfers at the accounts they share.

**What we need.**

1. An optional `hypothesis_id` on `flow-allocation`. Allocations with the same value belong together and may be added up within that hypothesis only.
2. Optionally, `parent_allocation_ids`: the allocations whose money this one passes on.

Valid example (`1.1.0` only as a suggestion, as in H-001):

```json
{
  "schema_version": "1.1.0",
  "allocation_id": "AL-002",
  "run_id": "R-001",
  "transaction_id": "TX-0005",
  "amount_minor": 19000000,
  "currency": "INR",
  "hypothesis_id": "H1",
  "parent_allocation_ids": ["AL-001"]
}
```

Missing-data example (valid: a run with a single hypothesis leaves both fields out):

```json
{
  "schema_version": "1.1.0",
  "allocation_id": "AL-001",
  "run_id": "R-001",
  "transaction_id": "TX-0003",
  "amount_minor": 44000000,
  "currency": "INR"
}
```

**Until then.** Allocations are never added up. A transfer shows an attributed amount only if exactly one allocation names it. Otherwise each allocation is listed on its own, marked "not combined". This applies in the AFCE view, the Network Explorer and the inspector.

## H-009: state of an AFCE run that is not finished

- **Owner:** Shrikar (backend APIs), with Aradhya
- **Status:** open
- **Contract:** `contracts/api/README.md`, `GET /analysis/afce/{run_id}`

**Problem.** The planned route returns `engine/afce-result` only once a run is complete. The workstation cannot show that a run is queued, still running or failed, and it cannot tell a missing run from one that is not finished. `budget_exhausted` is the only sign of a partial result.

**What we need.**

1. What the route returns before a run completes (for example `202` with a status), and the status values.
2. How a failed run is reported, using `common/error` (every field of it is required).
3. Whether a run that ran out of budget can also have failed, or only be partial.

Valid example of a status response (field names are suggestions):

```json
{ "schema_version": "1.0.0", "run_id": "R-003", "status": "running" }
```

Missing-data example (valid: a failed run with no result has no `allocation_ids`, only the error):

```json
{
  "schema_version": "1.0.0",
  "run_id": "R-004",
  "status": "failed",
  "error": {
    "schema_version": "1.0.0",
    "code": "engine_timeout",
    "message": "The run stopped before it finished.",
    "request_id": "REQ-77"
  }
}
```

**Until then.** A run is shown only once its result exists. A result with `budget_exhausted: true` is labelled "Partial run: search budget exhausted", in the status panel, above the diagram and with a dashed frame around it.

## H-010: reviewing a bystander, not only a case

- **Owner:** Shrikar (backend APIs), with Mayur, whose assessments are reviewed
- **Status:** open
- **Contract:** `investigation/feedback`, `intelligence/bystander-assessment`, `contracts/api/README.md` (`POST /cases/{case_id}/feedback`)

**Problem.** Every `intelligence/bystander-assessment` has `review_required: true`, but `investigation/feedback` can only name a case, and it allows no other fields. A reviewer cannot record a decision about bystander account M, or about the assessment in a given run. Aegis can only send a decision on the whole case.

**What we need.**

1. A way to name what was reviewed: the account and the run of the assessment, or an assessment ID.
2. The decision values for a bystander review, what each means, and confirmation that none of them blocks, freezes or changes an account.
3. Whether a bystander review changes the case status.

Field names and the decision value below are suggestions.

Valid example:

```json
{
  "schema_version": "1.0.0",
  "case_id": "CASE-001",
  "decision": "bystander_confirmed",
  "reviewed_at": "2026-01-01T11:05:00Z",
  "reviewer_id": "reviewer-demo",
  "account_id": "M",
  "run_id": "R-001"
}
```

Missing-data example (invalid: an account without its run is ambiguous, because each run has its own assessment, so the API must reject it):

```json
{
  "schema_version": "1.0.0",
  "case_id": "CASE-001",
  "decision": "bystander_confirmed",
  "reviewed_at": "2026-01-01T11:05:00Z",
  "reviewer_id": "reviewer-demo",
  "account_id": "M"
}
```

**Until then.** Aegis reuses the case decisions Approve and Clear (H-005). Next to the buttons it says that this is a decision on the case, not on the bystander account, and that no account action is taken.

## H-011: emergence timing, what exposure measures, and bystander reasons

- **Owner:** Mayur (bystanders, chronology), with Harsh for ring records
- **Status:** open
- **Contract:** `intelligence/emergence`, `intelligence/timeline`, `intelligence/bystander-assessment`

**Problem.**

- `intelligence/emergence` has one record per ring with `estimated_at` and `detected_at`. A replay must not show a record before it existed, but nothing says when that was, or whether the estimate changes at later snapshots.
- `exposure_minor` is not defined, so the workstation cannot describe it beyond "exposure".
- An assessment carries no reasons or signs of legitimate behaviour, so a reviewer sees an amount and nothing about why the account may be a bystander.
- The demo's timeline for SYN-C1 lists S1, but there is no ring record at S1. The contracts do not say whether that is allowed.

**What we need.**

1. When an emergence record becomes known. If an estimate can change, a `snapshot_id` on each record, so a replay can show the estimate known at that time.
2. A one-line definition of `exposure_minor`.
3. Optional reasons or indicators on an assessment, as stable codes with display text.
4. Whether every snapshot in `intelligence/timeline.snapshot_ids` has an `ml/candidate-ring` record for the ring.

Field names below are suggestions.

Valid example (an emergence record that says which snapshot it was made at):

```json
{
  "schema_version": "1.0.0",
  "ring_id": "SYN-C1",
  "estimated_at": "2026-01-01T10:00:00Z",
  "detected_at": "2026-01-01T10:40:00Z",
  "snapshot_id": "S2"
}
```

Missing-data example (valid: an assessment with no reasons supplied, shown as "None supplied", never as "no reason to doubt"):

```json
{
  "schema_version": "1.0.0",
  "account_id": "M",
  "run_id": "R-001",
  "evidence_ids": ["EV-001"],
  "exposure_minor": 200000,
  "currency": "INR",
  "review_required": true,
  "reasons": []
}
```

**Until then.**

- Chronos treats an emergence record as known from its `detected_at`. Before the replay reaches that time, it shows neither the estimated mark nor the detected one.
- Aegis shows exposure as supplied, says that exposure is not involvement, and shows reasons as "None supplied (awaiting Mayur, H-011)".
- Chronos shows the ring timeline as supplied, and says when a snapshot has no ring record.

## H-012: a counterfactual route, scenario IDs, status, deltas and "no result"

- **Owner:** Aradhya (Prism engine), with Shrikar (backend APIs)
- **Status:** open
- **Contract:** `engine/counterfactual-request`, `engine/counterfactual-result`, `contracts/api/README.md` (no counterfactual route is planned)

**Problem.**

- There is no planned route for sending an `engine/counterfactual-request` or getting its result.
- The request needs a `scenario_id`, but nothing says who assigns it.
- Nothing says how long a scenario takes, how to follow it, or whether it can be cancelled.
- `engine/counterfactual-result` requires `simulated_run_id` and `affected_account_ids`, so there is no way to say "no result for this selection" apart from a failure.
- The result carries no deltas. The workstation must not work them out, so Prism shows "Deltas: not supplied".

**What we need.**

1. A route to submit a request and to read its result.
2. Who assigns `scenario_id`: the client, as Prism does now, or the server, as `POST /simulations` does.
3. A status for a scenario that is not finished (for example pending, completed, failed), and whether it can be cancelled.
4. A way to say that there is no result for this run and set of excluded accounts, distinct from a failure.
5. Optional deltas, if the engine produces them: per account, in integer minor units with a currency, never added up across currencies or alternative hypotheses.
6. Confirmation that the simulated run's `engine/afce-result` and allocations are served like any other run (`GET /analysis/afce/{run_id}`), on the baseline's snapshot.

Field names below are suggestions.

Valid example (a completed scenario with deltas supplied):

```json
{
  "schema_version": "1.0.0",
  "scenario_id": "SYN-CF-1",
  "baseline_run_id": "R-001",
  "simulated_run_id": "SYN-R-901",
  "affected_account_ids": ["B", "M"],
  "status": "completed",
  "deltas": [{ "account_id": "B", "attributed_out_change_minor": -200000, "currency": "INR" }]
}
```

Missing-data example (needs a schema change, because today `simulated_run_id` and `affected_account_ids` are required: no result for this selection, which Prism shows as "Unavailable", never as a made-up graph):

```json
{
  "schema_version": "1.0.0",
  "scenario_id": "SYN-CF-2",
  "baseline_run_id": "R-001",
  "status": "unavailable"
}
```

**Until then.**

- Prism makes scenario IDs in the browser (`SYN-CF-<n>`), one per submission.
- The fixture source looks results up by baseline run and the set of excluded accounts, in any order. Only two synthetic results exist, both on R-001: excluding M (SYN-R-901) and excluding C (SYN-R-902). Any other selection, and every selection on SYN-R-002, has none and shows "Unavailable".
- A scenario is shown only against the run it was submitted with. A result that arrives after the case or the run changed is ignored.
- Deltas show as "Not supplied".

## H-013: following a simulation job, and releasing ground truth for evaluation

- **Owner:** Mayur (simulation), with Shrikar (backend APIs)
- **Status:** open
- **Contract:** `simulation/configuration`, `simulation/simulation-result`, `simulation/ground-truth`, `contracts/interfaces/simulation-to-engine.md`, `contracts/api/README.md` (`POST /simulations`)

**Problem.**

- `POST /simulations` is planned to answer 202 with a `scenario_id`, but no route says how the job is going, whether it failed, or where its `simulation/simulation-result` is.
- `simulation-to-engine.md` says to withhold the planted ground truth for independent evaluation, but no route or rule says when it may be released, or to whom.

**What we need.**

1. A status route for a simulation job (for example `GET /simulations/{scenario_id}`): queued, running, completed or failed, with the result once completed.
2. Whether running the same configuration again gives the same dataset, and who assigns `dataset_id`.
3. An approved way to release ground truth for evaluation: the route, who may call it, and the condition, for example only after detection output for that scenario has been recorded. Confirmation that detection services never receive it.
4. Optionally, a way to record the captured detection output on the server, so that an evaluation can be checked later.

Field names below are suggestions.

Valid example (a completed job):

```json
{
  "schema_version": "1.0.0",
  "scenario_id": "SCN-layered-01",
  "status": "completed",
  "result": {
    "schema_version": "1.0.0",
    "scenario_id": "SCN-layered-01",
    "dataset_id": "synthetic-demo-01",
    "event_count": 17,
    "synthetic": true
  }
}
```

Missing-data example (valid: a running job has no result yet, which the Lab shows as waiting, never as a guessed event count):

```json
{
  "schema_version": "1.0.0",
  "scenario_id": "SCN-layered-02",
  "status": "running"
}
```

**Until then.**

- The Lab says "Fixture demo: no backend job was started". Its lifecycle is three static steps: configuration checked, handled by the fixture, then the synthetic result or "Unavailable". The fixture answers one configuration: SCN-layered-01, seed 7, 17 events.
- Ground truth is loaded only in the Lab's evaluation mode, after detection output is captured and the toggle is turned on. It is hidden and dropped from the cache when the case or dataset changes, when output is captured again, and when the Lab is left. A unit test fails if any other module uses it.
- The comparison lists both sides with "also in the other list" markers and computes no precision, recall or score.

## H-014: descriptor feature names, link timing and evidence, and operations

- **Owner:** Mayur (fingerprints, links, chronology)
- **Status:** open
- **Contract:** `intelligence/fingerprint`, `intelligence/network-link`, `intelligence/operation`, `contracts/api/README.md`

**Problem.**

- `intelligence/fingerprint` has a `descriptor_version` and a `vector`, but nothing names what each position measures, its unit or its scale. Genome labels them "feature 1 (unlabelled)" and so on, and says the scale is not supplied.
- `intelligence/network-link` has no time, so a replay cannot tell when a link became known. Nexus shows a link once both of its rings have a record at the replay time.
- Nothing says what a `shared_identifier` link's `evidence_ids` point to. The legend calls it "Shared identifier (verified)", from the design tokens, not from a contract.
- `intelligence/operation` exists, but no route serves it and no fixture has one. Nexus never groups rings itself.

**What we need.**

1. Approved feature metadata per `descriptor_version`: a name, a unit and the expected range for each position, in vector order. Genome will show these names only from this metadata.
2. An optional time on a network link, either the `snapshot_id` it was found in or an `observed_at` time.
3. What a `shared_identifier` link's evidence is, and whether "verified" is the right word.
4. Who serves `intelligence/operation`, and on which route.

Field names below are suggestions.

Valid example (descriptor metadata):

```json
{
  "schema_version": "1.0.0",
  "descriptor_version": "fixture-desc-0",
  "features": [
    { "name": "fan_out_ratio", "unit": "ratio", "min": 0, "max": 1 },
    { "name": "median_hold_minutes", "unit": "minutes", "min": 0, "max": null }
  ]
}
```

Missing-data example (valid: no approved names yet, which Genome shows as "feature n (unlabelled)", never as a guessed name):

```json
{
  "schema_version": "1.0.0",
  "descriptor_version": "fixture-desc-1",
  "features": []
}
```

Valid example (a link with the snapshot it was found in):

```json
{
  "schema_version": "1.1.0",
  "source_ring_id": "SYN-C2",
  "target_ring_id": "SYN-C1",
  "kind": "observed_transfer",
  "evidence_ids": ["EV-004"],
  "snapshot_id": "S3"
}
```

**Until then.**

- Genome draws the vectors exactly as supplied, with zero always on the axis, and compares only fingerprints with the same `descriptor_version` and length. Supplied similarity links are listed as leads; no similarity is computed.
- Nexus draws only supplied rings and links, observed transfers and shared identifiers solid and similarity dashed, and says operations are "Unavailable".

## H-015: engine stream telemetry

- **Owner:** Shrikar (backend APIs, replay transport)
- **Status:** open
- **Contract:** none yet; `contracts/events/README.md` has no telemetry event

**Problem.** The Telemetry view can measure this browser, but nothing reports the engine stream's latency or throughput, so that panel says "Unavailable (awaiting Shrikar, H-015)".

**What we need.** A telemetry payload, as an event on the replay stream or a route, with the measuring window and who measured it. Integer milliseconds and counts. Field names below are suggestions.

Valid example:

```json
{
  "schema_version": "1.0.0",
  "measured_by": "replay-service",
  "window_start": "2026-01-01T11:00:00Z",
  "window_end": "2026-01-01T11:01:00Z",
  "events_sent": 1800,
  "latency_ms_p50": 12,
  "latency_ms_p95": 41
}
```

Missing-data example (valid: latency was not measured in this window, so the panel shows "Unavailable", never 0):

```json
{
  "schema_version": "1.0.0",
  "measured_by": "replay-service",
  "window_start": "2026-01-01T11:01:00Z",
  "window_end": "2026-01-01T11:02:00Z",
  "events_sent": 0
}
```

**Until then.** Telemetry shows only what this browser measured, labelled "Measured in this browser", and the engine panel is "Unavailable".

## H-016: ML benchmark results and AFCE run context

- **Owner:** Harsh (models), with Aradhya (AFCE engine)
- **Status:** open
- **Contract:** `engine/search-metrics` (explored, pruned, elapsed_ms only); nothing for ML results

**Problem.**

- No contract carries ML benchmark results, so Benchmarks cannot show any model metric.
- `engine/search-metrics` has no run context: hardware, build, search budget or settings. A reader cannot tell whether two runs are comparable.

**What we need.**

1. An ML benchmark payload: dataset, split, model and version, baseline, metric name and value, and how many runs or seeds it covers.
2. Optional run context on search metrics or the AFCE result: budget, settings, hardware and build.

Field names below are suggestions.

Valid example (one ML result):

```json
{
  "schema_version": "1.0.0",
  "benchmark_id": "SYN-BM-1",
  "dataset_id": "synthetic-demo-01",
  "split": "test",
  "model": "ring-detector",
  "model_version": "0.1.0",
  "baseline": "degree-heuristic",
  "metric": "average_precision",
  "value": 0.71,
  "runs": 5
}
```

Missing-data example (valid: no baseline was run, so Benchmarks shows the baseline as "Unavailable" and no comparison):

```json
{
  "schema_version": "1.0.0",
  "benchmark_id": "SYN-BM-2",
  "dataset_id": "synthetic-demo-01",
  "split": "test",
  "model": "ring-detector",
  "model_version": "0.1.0",
  "metric": "average_precision",
  "value": 0.68,
  "runs": 1
}
```

**Until then.** Benchmarks charts only the supplied search metrics, per run the replay has reached, and shows ML results and run context as "Unavailable".

## H-017: mounting the report view

- **Owner:** Samruddhi (reports, validation, presentation)
- **Status:** open
- **Contract:** `investigation/report`; `src/features/reports/CONTRACT.md`

**Problem.** `src/features/reports/` has no component yet. The workstation must not guess its path, export or props, and must not render the report itself.

**What we need.**

1. The component's path and export, for example `src/features/reports/components/ReportView.tsx`, exporting `ReportView`.
2. Agreement on its props. Proposed: `{ caseId: string; report: Report }`, where `report` has already passed the workstation's `investigation/report` check (`src/utils/report.ts`).
3. Who resolves `evidence_ids` into evidence records: her view, or the workstation passing them in.

Valid example (what the workstation would pass):

```json
{
  "caseId": "CASE-001",
  "report": {
    "schema_version": "1.0.0",
    "case_id": "CASE-001",
    "evidence_ids": ["EV-001", "EV-002", "EV-003", "SYN-EV-201"],
    "summary": "SYNTHETIC fixture report, not produced by the report pipeline",
    "generated_at": "2026-01-01T11:05:00Z"
  }
}
```

Missing-data example: CASE-002 has no report, so nothing is passed and the route says "No report supplied for CASE-002.".

**Until then.** `src/app/ReportMount.tsx` fetches the active case's report (fixture only; the route `GET /cases/{case_id}/report` comes in M8), checks it, and says whether a valid report is ready, names every problem with an invalid one, or says there is none. It never renders the summary or evidence.
