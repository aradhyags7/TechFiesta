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

**Until then.** `src/api/queries/caseContext.ts` reads `run_id` from the case's evidence. If the evidence names no run, or more than one, the run shows as "Unavailable".
