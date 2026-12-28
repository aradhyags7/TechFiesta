/**
 * The ONE seam between the workstation and its data.
 *
 * Views never import fixtures or fetch directly: they call TanStack Query hooks
 * in api/queries, which call the active DataSource: the fixture (mockSource.ts,
 * the default) or the live API (httpSource.ts), chosen in the top bar. The live
 * source uses only routes the backend implements; do not invent endpoint paths.
 *
 * Every method returns contract types (api/generated/contracts.ts) unchanged.
 * Missing records resolve to `undefined`/omitted, never to fabricated values.
 */
import type { CreateRunResponse, RunStatusResponse } from "./httpSource";
import type {
  AccountRole,
  AfceResult,
  CandidateRing,
  Case,
  CounterfactualRequest,
  CounterfactualResult,
  Emergence,
  Evidence,
  Explanation,
  Feedback,
  AuditEvent,
  FlowAllocation,
  GroundTruth,
  NetworkLink,
  Operation,
  Report,
  RiskScore,
  Scenario,
  SearchMetrics,
  SimulationConfiguration,
  SimulationResult,
  Snapshot,
  Timeline,
  Transaction,
} from "./generated/contracts";
import type {
  BackendAccount,
  BackendAccountDetail,
  BackendAfceJobStatus,
  BackendAfceRequest,
  BackendBystanderAssessment,
  BackendCounterparty,
  BackendFingerprint,
  BackendRunContext,
  BackendTelemetry,
  Page,
} from "./backendContracts";

export type SourceMode = "fixture" | "live";

export interface DataSource {
  readonly mode: SourceMode;
  /** Shown in the top bar, e.g. "Synthetic fixture" or the API base URL. */
  readonly label: string;

  getScenario(): Promise<Scenario | undefined>;
  listSnapshots(): Promise<Snapshot[]>;
  listTransactions(params: { asOf?: string; cursor?: string }): Promise<Transaction[]>;
  getNextTransactionsCursor?(): string | null;
  listCases(): Promise<Case[]>;
  getCase(caseId: string): Promise<Case | undefined>;
  listCandidateRings(snapshotId?: string): Promise<CandidateRing[]>;
  /**
   * Live: each account's latest score at or before `asOf` (undefined: now).
   * Fixture: every score; the views keep those at or before the cursor.
   */
  listRiskScores(accountIds: string[], asOf?: string): Promise<RiskScore[]>;
  listAccountRoles(ringId: string, snapshotId: string): Promise<AccountRole[]>;
  getAfceResult(runId: string): Promise<AfceResult | undefined>;
  listFlowAllocations(runId: string): Promise<FlowAllocation[]>;
  getSearchMetrics(runId: string): Promise<SearchMetrics | undefined>;
  /**
   * Live: the AFCE run's `run_context`, or undefined when the run or its context
   * is not there. It is built when the run is read (backendContracts.ts). The
   * fixture has none, so it answers Unavailable.
   */
  getAfceRunContext(runId: string): Promise<BackendRunContext | undefined>;
  /** Returns only the evidence that exists; callers detect unresolved IDs. */
  listEvidence(evidenceIds: string[]): Promise<Evidence[]>;
  /** Live: with the coded outlook, reasons and uncertainties when the API stores them. */
  listBystanderAssessments(runId: string): Promise<BackendBystanderAssessment[]>;
  listExplanations(caseId: string): Promise<Explanation[]>;
  getTimeline(ringId: string): Promise<Timeline | undefined>;
  getEmergence(ringId: string): Promise<Emergence | undefined>;
  /** Live: with `descriptors` (name, unit, bounds per position) when the worker stored them. */
  listFingerprints(): Promise<BackendFingerprint[]>;
  listNetworkLinks(): Promise<NetworkLink[]>;
  /**
   * intelligence/operation records, as supplied. Live: GET /operations. The
   * fixture has none, so it answers Unavailable; nothing groups rings itself.
   */
  listOperations(): Promise<Operation[]>;
  /**
   * Live: GET /telemetry, what the API measured about itself (H-015). The fixture
   * has no engine, so it answers Unavailable.
   */
  getEngineTelemetry(): Promise<BackendTelemetry>;
  /**
   * /accounts, live only (H-020: routes on main, no schema in contracts/ yet).
   * Accounts with a transfer at or before the snapshot, a page at a time. The
   * fixture has no account records, so all three answer Unavailable.
   */
  listAccounts(snapshotId: string, cursor?: string): Promise<Page<BackendAccount>>;
  /** One account at the snapshot, or undefined when the API has no such account. */
  getAccount(accountId: string, snapshotId: string): Promise<BackendAccountDetail | undefined>;
  listCounterparties(accountId: string, snapshotId: string, cursor?: string): Promise<Page<BackendCounterparty>>;
  /**
   * investigation/report for a case, or undefined if it has none. Planned as
   * GET /cases/{case_id}/report; the backend does not serve it yet, so live mode
   * shows it as Unavailable (H-018).
   * Callers check the payload (utils/report.ts) before passing it on.
   */
  getReport(caseId: string): Promise<Report | undefined>;
  /**
   * Prism. Resolves to undefined when there is no result for this run and set of
   * excluded accounts. No route is planned yet, nor a way to say "no result"
   * (awaiting Aradhya and Shrikar, H-012).
   */
  submitCounterfactual(req: CounterfactualRequest): Promise<CounterfactualResult | undefined>;
  submitFeedback(feedback: Feedback): Promise<AuditEvent>;
  /**
   * Lab, live only: POST /analysis/afce. Resolves to the status the API answers
   * (`queued`, or the run's current status when the same request is sent again).
   * The fixture runs no engine, so it answers Unavailable.
   */
  submitAfceJob(req: BackendAfceRequest): Promise<BackendAfceJobStatus>;
  /**
   * Lab, live only: the run's status from GET /analysis/afce/{run_id}, or
   * undefined when the API has no such run. A run with a stored result is answered
   * with the result, which counts as `completed`.
   */
  getAfceJob(runId: string): Promise<BackendAfceJobStatus | undefined>;
  /**
   * Lab, fixture only: the synthetic result for this configuration. Undefined: no
   * result. The live API serves no simulation/simulation-result, so it answers
   * Unavailable (H-013).
   */
  submitSimulation(configuration: SimulationConfiguration): Promise<SimulationResult | undefined>;
  /**
   * Lab, live only: POST /simulations. Resolves to the run the API started, as it
   * answers it. The fixture starts no run, so it answers Unavailable.
   */
  startSimulationRun(configuration: SimulationConfiguration): Promise<CreateRunResponse>;
  /** Lab, live only: that run from GET /simulations/{run_id}, or undefined when the API has no such run. */
  getSimulationRun(runId: string): Promise<RunStatusResponse | undefined>;
  /**
   * Withheld planted truth. Only the Lab's evaluation mode may call this, and
   * only after detection output is captured (tests/unit/lab.test.tsx checks).
   */
  getGroundTruth(scenarioId: string): Promise<GroundTruth | undefined>;
  /**
   * Forgets answers the source keeps between calls (live: the /snapshots answer,
   * failed and unusable ones included). Called on Try again and when the live
   * stream reconnects; a mode switch makes a new source.
   */
  refresh?(): void;
}
