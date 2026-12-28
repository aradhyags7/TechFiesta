/**
 * Fixture-backed DataSource. Clearly synthetic. Adds small latency so loading
 * states are visible during development.
 */
import type { CounterfactualRequest } from "./generated/contracts";
import { Unavailable } from "./http";
import type { DataSource } from "./source";
import * as fx from "@/mocks/fixtures/syntheticDemo";

const NO_ACCOUNTS = "the synthetic fixture has no account records; switch to the live API";

const sameSet = (a: string[], b: string[]) => {
  const x = new Set(a);
  const y = new Set(b);
  return x.size === y.size && [...x].every((id) => y.has(id));
};

/** The fixture result for this run and set of excluded accounts, in any order. */
export function findCounterfactual(list: fx.CounterfactualFixture[], req: Pick<CounterfactualRequest, "run_id" | "excluded_account_ids">) {
  return list.find((f) => f.run_id === req.run_id && sameSet(f.excluded_account_ids, req.excluded_account_ids));
}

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
  // Simulated runs are found only by their ID, which only a counterfactual result names.
  getAfceResult: (runId) => delay([...fx.afceResults, ...fx.counterfactualRuns].find((r) => r.run_id === runId)),
  listFlowAllocations: (runId) => delay([...fx.flowAllocations, ...fx.counterfactualAllocations].filter((a) => a.run_id === runId)),
  getSearchMetrics: (runId) => delay(fx.searchMetrics.find((m) => m.run_id === runId)),
  getAfceRunContext: () => Promise.reject(new Unavailable("Run context", "the synthetic fixture has none; the live API sends it with each AFCE run")),
  listEvidence: (ids) => delay(fx.evidence.filter((e) => ids.includes(e.evidence_id))),
  listBystanderAssessments: (runId) => delay(fx.bystanderAssessments.filter((b) => b.run_id === runId)),
  listExplanations: (caseId) => delay(fx.explanations.filter((e) => e.case_id === caseId)),
  getTimeline: (ringId) => delay(fx.timelines.find((t) => t.ring_id === ringId)),
  getEmergence: (ringId) => delay(fx.emergences.find((e) => e.ring_id === ringId)),
  listFingerprints: () => delay(fx.fingerprints),
  listNetworkLinks: () => delay(fx.networkLinks),
  // The fixture has no intelligence/operation record, and none is made up.
  listOperations: () => Promise.reject(new Unavailable("Operations", "the synthetic fixture has no operation records")),
  getEngineTelemetry: () => Promise.reject(new Unavailable("API telemetry", "the synthetic fixture has no engine; switch to the live API")),
  listAccounts: () => Promise.reject(new Unavailable("Accounts", NO_ACCOUNTS)),
  getAccount: () => Promise.reject(new Unavailable("Accounts", NO_ACCOUNTS)),
  listCounterparties: () => Promise.reject(new Unavailable("Counterparties", NO_ACCOUNTS)),
  getReport: (caseId) => delay(fx.reports.find((r) => r.case_id === caseId)),

  // The fixture cannot run the engine. It looks the request up among the
  // synthetic results and answers with exactly what the v1 counterfactual-result
  // schema carries, or with nothing. It never makes a result up.
  submitCounterfactual: (req) => {
    const found = findCounterfactual(fx.counterfactualResults, req);
    return delay(
      found && {
        schema_version: "1.0.0" as const,
        scenario_id: req.scenario_id,
        baseline_run_id: found.run_id,
        simulated_run_id: found.simulated_run_id,
        affected_account_ids: [...found.affected_account_ids],
      },
      600,
    );
  },
  submitFeedback: (fb) =>
    delay({
      schema_version: "1.0.0" as const,
      event_id: `AUD-${Date.now()}`,
      case_id: fb.case_id,
      actor_id: fb.reviewer_id,
      action: `feedback:${fb.decision}`,
      timestamp: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
    }),
  // No job is started: the configuration is looked up among the synthetic ones.
  submitSimulation: (c) =>
    delay(
      fx.simulationRuns.find(
        (r) => r.configuration.scenario_id === c.scenario_id && r.configuration.seed === c.seed && r.configuration.event_count === c.event_count,
      )?.result,
    ),
  startSimulationRun: () => Promise.reject(new Unavailable("Simulation runs", "the synthetic fixture starts no run; switch to the live API")),
  getSimulationRun: () => Promise.reject(new Unavailable("Simulation runs", "the synthetic fixture starts no run; switch to the live API")),
  // The fixture cannot run the engine, so it starts no AFCE job and has no job status.
  submitAfceJob: () => Promise.reject(new Unavailable("AFCE jobs", "the synthetic fixture runs no engine; switch to the live API")),
  getAfceJob: () => Promise.reject(new Unavailable("AFCE jobs", "the synthetic fixture runs no engine; switch to the live API")),
  getGroundTruth: (scenarioId) => delay(fx.groundTruth.scenario_id === scenarioId ? fx.groundTruth : undefined),
};
