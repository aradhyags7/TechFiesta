/** Server-cache keys. Always include the context IDs that scope a payload. */
export const qk = {
  scenario: () => ["scenario"] as const,
  snapshots: () => ["snapshots"] as const,
  transactions: (asOf?: string) => ["transactions", { asOf }] as const,
  cases: () => ["cases"] as const,
  case: (caseId: string) => ["case", caseId] as const,
  caseContext: (caseId: string) => ["caseContext", caseId] as const,
  rings: (snapshotId?: string) => ["rings", { snapshotId }] as const,
  /** asOf undefined: the latest at or before now (live), or every score (fixture). */
  riskScores: (accountIds: string[], asOf?: string) => ["riskScores", [...accountIds].sort(), { asOf }] as const,
  roles: (ringId: string, snapshotId: string) => ["roles", ringId, snapshotId] as const,
  afce: (runId: string) => ["afce", runId] as const,
  allocations: (runId: string) => ["allocations", runId] as const,
  searchMetrics: (runId: string) => ["searchMetrics", runId] as const,
  evidence: (ids: string[]) => ["evidence", [...ids].sort()] as const,
  bystanders: (runId: string) => ["bystanders", runId] as const,
  explanations: (caseId: string) => ["explanations", caseId] as const,
  timeline: (ringId: string) => ["timeline", ringId] as const,
  emergence: (ringId: string) => ["emergence", ringId] as const,
  fingerprints: () => ["fingerprints"] as const,
  networkLinks: () => ["networkLinks"] as const,
  operations: () => ["operations"] as const,
  /** GET /telemetry: the API's own measurements. */
  engineTelemetry: () => ["engineTelemetry"] as const,
  runContext: (runId: string) => ["runContext", runId] as const,
  /** /accounts pages, scoped by the snapshot they were read at. */
  accounts: (snapshotId: string) => ["accounts", snapshotId] as const,
  account: (accountId: string, snapshotId: string) => ["account", accountId, snapshotId] as const,
  counterparties: (accountId: string, snapshotId: string) => ["counterparties", accountId, snapshotId] as const,
  /** Lab: the status of an AFCE job submitted from the browser. */
  afceJob: (runId: string) => ["afceJob", runId] as const,
  simulationRun: (runId: string) => ["simulationRun", runId] as const,
  report: (caseId: string) => ["report", caseId] as const,
  /** Lab evaluation mode only. */
  groundTruth: (scenarioId: string) => ["groundTruth", scenarioId] as const,
  /** Mutation key: the counterfactual scenarios submitted on a case. ["counterfactual"] matches every case. */
  counterfactuals: (caseId: string) => ["counterfactual", caseId] as const,
};
