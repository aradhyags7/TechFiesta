/**
 * The ONE seam between the workstation and its data.
 *
 * Views never import fixtures or fetch directly: they call TanStack Query hooks
 * in api/queries, which call the active DataSource. Shrikar's HTTP/WebSocket
 * implementation will be a second DataSource (api/httpSource.ts) — do not invent
 * endpoint paths before contracts/api/README.md publishes them.
 *
 * Every method returns contract types (api/generated/contracts.ts) unchanged.
 * Missing records resolve to `undefined`/omitted, never to fabricated values.
 */
import type {
  AccountRole,
  AfceResult,
  BystanderAssessment,
  CandidateRing,
  Case,
  CounterfactualRequest,
  CounterfactualResult,
  Emergence,
  Evidence,
  Explanation,
  Feedback,
  AuditEvent,
  Fingerprint,
  FlowAllocation,
  NetworkLink,
  RiskScore,
  Scenario,
  SearchMetrics,
  Snapshot,
  Timeline,
  Transaction,
} from "./generated/contracts";

export type SourceMode = "fixture" | "live";

export interface DataSource {
  readonly mode: SourceMode;
  /** Shown in the top bar, e.g. "Synthetic fixture" or the API base URL. */
  readonly label: string;

  getScenario(): Promise<Scenario | undefined>;
  listSnapshots(): Promise<Snapshot[]>;
  listTransactions(params: { asOf?: string }): Promise<Transaction[]>;
  listCases(): Promise<Case[]>;
  getCase(caseId: string): Promise<Case | undefined>;
  listCandidateRings(snapshotId?: string): Promise<CandidateRing[]>;
  listRiskScores(accountIds: string[]): Promise<RiskScore[]>;
  listAccountRoles(ringId: string, snapshotId: string): Promise<AccountRole[]>;
  getAfceResult(runId: string): Promise<AfceResult | undefined>;
  listFlowAllocations(runId: string): Promise<FlowAllocation[]>;
  getSearchMetrics(runId: string): Promise<SearchMetrics | undefined>;
  /** Returns only the evidence that exists; callers detect unresolved IDs. */
  listEvidence(evidenceIds: string[]): Promise<Evidence[]>;
  listBystanderAssessments(runId: string): Promise<BystanderAssessment[]>;
  listExplanations(caseId: string): Promise<Explanation[]>;
  getTimeline(ringId: string): Promise<Timeline | undefined>;
  getEmergence(ringId: string): Promise<Emergence | undefined>;
  listFingerprints(): Promise<Fingerprint[]>;
  listNetworkLinks(): Promise<NetworkLink[]>;
  submitCounterfactual(req: CounterfactualRequest): Promise<CounterfactualResult>;
  submitFeedback(feedback: Feedback): Promise<AuditEvent>;
}
