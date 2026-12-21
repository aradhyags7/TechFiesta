/**
 * Fixture-backed DataSource. Clearly synthetic. Adds small latency so loading
 * states are visible during development.
 */
import type { DataSource } from "./source";
import * as fx from "@/mocks/fixtures/syntheticDemo";

const delay = <T,>(value: T, ms = 120): Promise<T> =>
  new Promise((resolve) => setTimeout(() => resolve(structuredClone(value)), ms));

export const mockSource: DataSource = {
  mode: "fixture",
  label: "Synthetic fixture",

  getScenario: () => delay(fx.scenario),
  listSnapshots: () => delay(fx.snapshots),
  listTransactions: ({ asOf }) =>
    delay(asOf ? fx.transactions.filter((t) => t.timestamp <= asOf) : fx.transactions),
  listCases: () => delay(fx.cases),
  getCase: (id) => delay(fx.cases.find((c) => c.case_id === id)),
  listCandidateRings: (snapshotId) =>
    delay(snapshotId ? fx.candidateRings.filter((r) => r.snapshot_id === snapshotId) : fx.candidateRings),
  listRiskScores: (ids) => delay(fx.riskScores.filter((s) => ids.includes(s.account_id))),
  listAccountRoles: (ringId, snapshotId) =>
    delay(fx.accountRoles.filter((r) => r.ring_id === ringId && r.snapshot_id === snapshotId)),
  getAfceResult: (runId) => delay(fx.afceResults.find((r) => r.run_id === runId)),
  listFlowAllocations: (runId) => delay(fx.flowAllocations.filter((a) => a.run_id === runId)),
  getSearchMetrics: (runId) => delay(fx.searchMetrics.find((m) => m.run_id === runId)),
  listEvidence: (ids) => delay(fx.evidence.filter((e) => ids.includes(e.evidence_id))),
  listBystanderAssessments: (runId) => delay(fx.bystanderAssessments.filter((b) => b.run_id === runId)),
  listExplanations: (caseId) => delay(fx.explanations.filter((e) => e.case_id === caseId)),
  getTimeline: (ringId) => delay(fx.timelines.find((t) => t.ring_id === ringId)),
  getEmergence: (ringId) => delay(fx.emergences.find((e) => e.ring_id === ringId)),
  listFingerprints: () => delay(fx.fingerprints),
  listNetworkLinks: () => delay(fx.networkLinks),

  // The fixture cannot run the engine. It returns run references only, exactly
  // what the v1 counterfactual-result schema carries — no invented deltas.
  submitCounterfactual: (req) =>
    delay(
      {
        schema_version: "1.0.0" as const,
        scenario_id: req.scenario_id,
        baseline_run_id: req.run_id,
        simulated_run_id: `${req.run_id}-sim-${req.scenario_id}`,
        affected_account_ids: [...req.excluded_account_ids],
      },
      600,
    ),
  submitFeedback: (fb) =>
    delay({
      schema_version: "1.0.0" as const,
      event_id: `AUD-${Date.now()}`,
      case_id: fb.case_id,
      actor_id: fb.reviewer_id,
      action: `feedback:${fb.decision}`,
      timestamp: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
    }),
};
