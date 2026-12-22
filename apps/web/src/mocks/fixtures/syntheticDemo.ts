/**
 * SYNTHETIC DEMO FIXTURE — not real data, not engine output.
 *
 * Every record follows contracts/schemas/v1 exactly so that Shrikar's API can
 * replace this file without touching views. Values are hand-picked to mirror the
 * illustrative example in the development plan (A → B → C/D → E → F, with M as
 * a potential bystander). Amounts are integer minor units (INR paise).
 *
 * The UI must show a "Synthetic fixture" badge whenever this source is active.
 */
import type {
  AccountRole,
  AfceResult,
  BystanderAssessment,
  CandidateRing,
  Case,
  Emergence,
  Evidence,
  Explanation,
  Fingerprint,
  FlowAllocation,
  GroundTruth,
  NetworkLink,
  Report,
  RiskScore,
  Scenario,
  SearchMetrics,
  SimulationConfiguration,
  SimulationResult,
  Snapshot,
  Timeline,
  Transaction,
} from "@/api/generated/contracts";

const V = "1.0.0" as const;
export const DATASET_ID = "synthetic-demo-01";
const INR = "INR";
/** Rupees → paise, only for writing this fixture readably. */
const rs = (rupees: number) => Math.round(rupees * 100);

const tx = (
  id: string,
  src: string,
  dst: string,
  rupees: number,
  time: string,
  channel = "UPI",
): Transaction => ({
  schema_version: V,
  transaction_id: id,
  source_account_id: src,
  destination_account_id: dst,
  amount_minor: rs(rupees),
  currency: INR,
  timestamp: `2026-01-01T${time}:00Z`,
  channel,
  dataset_id: DATASET_ID,
});

export const scenario: Scenario = {
  schema_version: V,
  scenario_id: "SCN-layered-01",
  dataset_id: DATASET_ID,
  synthetic: true,
};

/** Sorted by event time on purpose: replay relies on it. */
export const transactions: Transaction[] = [
  tx("TX-0001", "X1", "X2", 1_200, "09:40"),
  tx("TX-0002", "X3", "X1", 850, "09:48", "IMPS"),
  tx("TX-0003", "A", "B", 500_000, "10:00", "NEFT"),
  tx("TX-0004", "X2", "X4", 3_100, "10:04"),
  tx("TX-0005", "B", "C", 240_000, "10:12", "IMPS"),
  tx("TX-0006", "B", "D", 240_000, "10:14", "IMPS"),
  tx("TX-0007", "Y1", "Y2", 90_000, "10:16", "IMPS"),
  tx("TX-0008", "B", "M", 2_000, "10:20"),
  tx("TX-0009", "X4", "X5", 640, "10:22"),
  tx("TX-0010", "Y2", "Y3", 88_000, "10:27", "IMPS"),
  tx("TX-0011", "C", "E", 235_000, "10:31", "IMPS"),
  tx("TX-0012", "D", "E", 236_000, "10:33", "IMPS"),
  tx("TX-0013", "X5", "X3", 2_450, "10:38"),
  tx("TX-0014", "M", "X6", 15_000, "10:44", "NEFT"),
  tx("TX-0015", "E", "F", 460_000, "10:52", "RTGS"),
  tx("TX-0016", "Y3", "F", 85_000, "10:55", "IMPS"),
  tx("TX-0017", "X6", "X1", 990, "10:58"),
];

export const snapshots: Snapshot[] = [
  { schema_version: V, snapshot_id: "S1", graph_id: "G-demo", as_of: "2026-01-01T10:15:00Z" },
  { schema_version: V, snapshot_id: "S2", graph_id: "G-demo", as_of: "2026-01-01T10:40:00Z" },
  { schema_version: V, snapshot_id: "S3", graph_id: "G-demo", as_of: "2026-01-01T11:00:00Z" },
];

/**
 * SYNTHETIC rings and scores, hand-picked for this fixture. `ml/candidate-ring`
 * allows no extra fields, so the SYN- prefix in ring_id carries the label. A ring
 * keeps its ID across snapshots; F joins SYN-C1 only after its first transfer.
 */
export const candidateRings: CandidateRing[] = [
  { schema_version: V, ring_id: "SYN-C1", snapshot_id: "S2", account_ids: ["B", "C", "D", "E"], score: 0.64 },
  { schema_version: V, ring_id: "SYN-C2", snapshot_id: "S2", account_ids: ["Y1", "Y2", "Y3"], score: 0.46 },
  { schema_version: V, ring_id: "SYN-C1", snapshot_id: "S3", account_ids: ["B", "C", "D", "E", "F"], score: 0.87 },
  { schema_version: V, ring_id: "SYN-C2", snapshot_id: "S3", account_ids: ["Y1", "Y2", "Y3"], score: 0.61 },
];

/**
 * SYNTHETIC scores, hand-picked for this fixture. No model produced them. Each
 * account has several over time, so a replay shows them change. `ml/risk-score`
 * allows no extra fields, so score_id and model_version carry the label.
 */
export const riskScores: RiskScore[] = (
  [
    ["10:15", { B: 0.55, C: 0.3, D: 0.32 }],
    ["10:40", { B: 0.78, C: 0.62, D: 0.64, E: 0.58, M: 0.35, Y1: 0.41, Y2: 0.52, Y3: 0.44 }],
    ["10:55", { B: 0.88, C: 0.76, D: 0.77, E: 0.84, F: 0.7, M: 0.26, Y1: 0.53, Y2: 0.6, Y3: 0.56 }],
    ["11:00", { B: 0.91, C: 0.78, D: 0.8, E: 0.88, F: 0.83, M: 0.22, Y1: 0.58, Y2: 0.64, Y3: 0.6 }],
  ] as const
).flatMap(([time, scores]) =>
  Object.entries(scores).map(([account_id, score]) => ({
    schema_version: V,
    score_id: `SYN-RS-${account_id}-${time.replace(":", "")}`,
    account_id,
    score,
    model_version: "synthetic-fixture-0",
    as_of: `2026-01-01T${time}:00Z`,
  })),
);

export const cases: Case[] = [
  { schema_version: V, case_id: "CASE-001", ring_ids: ["SYN-C1"], evidence_ids: ["EV-001", "EV-002", "EV-003", "SYN-EV-201"], status: "open" },
  { schema_version: V, case_id: "CASE-002", ring_ids: ["SYN-C2"], evidence_ids: ["EV-004", "EV-005"], status: "triage" },
];

/**
 * Roles at 11:00 (S3) and SYNTHETIC earlier ones at 10:40 (S2), for the accounts
 * active by then. No model produced either.
 */
export const accountRoles: AccountRole[] = (
  [
    ["S2", [["B", "distributor", 0.64], ["C", "pass_through", 0.52], ["D", "pass_through", 0.5], ["E", "consolidator", 0.47], ["M", "bystander", 0.41], ["A", "unknown", 0.15]]],
    ["S3", [["B", "distributor", 0.82], ["C", "pass_through", 0.74], ["D", "pass_through", 0.71], ["E", "consolidator", 0.79], ["F", "exit", 0.68], ["M", "bystander", 0.55], ["A", "unknown", 0.2]]],
  ] as const
).flatMap(([snapshot_id, roles]) =>
  roles.map(([account_id, role, confidence]) => ({
    schema_version: V,
    account_id,
    ring_id: "SYN-C1",
    snapshot_id,
    role,
    confidence,
  })),
);

export const afceResults: AfceResult[] = [
  // SYNTHETIC earlier run on the 10:40 snapshot. It can only use transfers up to 10:40.
  {
    schema_version: V,
    run_id: "SYN-R-002",
    snapshot_id: "S2",
    allocation_ids: ["SYN-AL-201", "SYN-AL-202", "SYN-AL-203", "SYN-AL-204", "SYN-AL-205"],
    evidence_ids: ["SYN-EV-201"],
    budget_exhausted: false,
  },
  {
    schema_version: V,
    run_id: "R-001",
    snapshot_id: "S3",
    allocation_ids: ["AL-001", "AL-002", "AL-003", "AL-004", "AL-005", "AL-006", "AL-007"],
    evidence_ids: ["EV-001", "EV-002", "EV-003"],
    budget_exhausted: false,
  },
];

const al = (id: string, txId: string, rupees: number, run_id = "R-001"): FlowAllocation => ({
  schema_version: V,
  allocation_id: id,
  run_id,
  transaction_id: txId,
  amount_minor: rs(rupees),
  currency: INR,
});
/**
 * Attributed amounts. Some equal the observed amount and some are lower; none is
 * higher, and no account passes on more attributed money than it received
 * (A is the source). tests/unit/afce.test.tsx checks both.
 */
export const flowAllocations: FlowAllocation[] = [
  al("AL-001", "TX-0003", 440_000),
  al("AL-002", "TX-0005", 190_000),
  al("AL-003", "TX-0006", 240_000),
  al("AL-004", "TX-0008", 2_000),
  al("AL-005", "TX-0011", 180_000),
  al("AL-006", "TX-0012", 236_000),
  al("AL-007", "TX-0015", 400_000),
  // SYNTHETIC: the 10:40 run attributed less, with fewer transfers known.
  al("SYN-AL-201", "TX-0003", 420_000, "SYN-R-002"),
  al("SYN-AL-202", "TX-0005", 180_000, "SYN-R-002"),
  al("SYN-AL-203", "TX-0006", 230_000, "SYN-R-002"),
  al("SYN-AL-204", "TX-0011", 170_000, "SYN-R-002"),
  al("SYN-AL-205", "TX-0012", 225_000, "SYN-R-002"),
];

/**
 * SYNTHETIC simulated runs for Prism. No engine produced them: they stand for
 * what a run on S3 with some accounts excluded might return. Transfers to or
 * from an excluded account get no allocation, and the same two rules as above
 * hold (tests/unit/prism.test.tsx checks). They are kept apart from
 * `afceResults` so that no case, and no detection view, ever finds them.
 */
export const counterfactualRuns: AfceResult[] = [
  // R-001 with M excluded: only B's attributed transfer to M goes.
  {
    schema_version: V,
    run_id: "SYN-R-901",
    snapshot_id: "S3",
    allocation_ids: ["SYN-AL-901", "SYN-AL-902", "SYN-AL-903", "SYN-AL-905", "SYN-AL-906", "SYN-AL-907"],
    evidence_ids: [],
    budget_exhausted: false,
  },
  // R-001 with C excluded: the money reaches E through D only, so less reaches F.
  {
    schema_version: V,
    run_id: "SYN-R-902",
    snapshot_id: "S3",
    allocation_ids: ["SYN-AL-911", "SYN-AL-913", "SYN-AL-914", "SYN-AL-916", "SYN-AL-917"],
    evidence_ids: [],
    budget_exhausted: false,
  },
];

export const counterfactualAllocations: FlowAllocation[] = [
  al("SYN-AL-901", "TX-0003", 440_000, "SYN-R-901"),
  al("SYN-AL-902", "TX-0005", 190_000, "SYN-R-901"),
  al("SYN-AL-903", "TX-0006", 240_000, "SYN-R-901"),
  al("SYN-AL-905", "TX-0011", 180_000, "SYN-R-901"),
  al("SYN-AL-906", "TX-0012", 236_000, "SYN-R-901"),
  al("SYN-AL-907", "TX-0015", 400_000, "SYN-R-901"),
  al("SYN-AL-911", "TX-0003", 440_000, "SYN-R-902"),
  al("SYN-AL-913", "TX-0006", 240_000, "SYN-R-902"),
  al("SYN-AL-914", "TX-0008", 2_000, "SYN-R-902"),
  al("SYN-AL-916", "TX-0012", 236_000, "SYN-R-902"),
  al("SYN-AL-917", "TX-0015", 230_000, "SYN-R-902"),
];

/**
 * SYNTHETIC counterfactual results, found by baseline run and the set of
 * excluded accounts, in any order. The data source copies the request's
 * scenario_id into the result. Nothing else has a result: there is none for
 * SYN-R-002, the 10:40 run, at all.
 */
export interface CounterfactualFixture {
  run_id: string;
  excluded_account_ids: string[];
  simulated_run_id: string;
  affected_account_ids: string[];
}
export const counterfactualResults: CounterfactualFixture[] = [
  { run_id: "R-001", excluded_account_ids: ["M"], simulated_run_id: "SYN-R-901", affected_account_ids: ["B", "M"] },
  { run_id: "R-001", excluded_account_ids: ["C"], simulated_run_id: "SYN-R-902", affected_account_ids: ["B", "C", "E", "F"] },
];

/**
 * SYNTHETIC simulation for the Lab: the one configuration the fixture answers.
 * Its result is this file's own scenario and dataset, so the Lab can replay and
 * evaluate what is loaded. Any other configuration has no result.
 */
export const simulationRuns: { configuration: SimulationConfiguration; result: SimulationResult }[] = [
  {
    configuration: { schema_version: V, scenario_id: "SCN-layered-01", seed: 7, event_count: 17 },
    result: { schema_version: V, scenario_id: "SCN-layered-01", dataset_id: DATASET_ID, event_count: 17, synthetic: true },
  },
];

export const searchMetrics: SearchMetrics[] = [
  { schema_version: V, run_id: "SYN-R-002", explored: 612, pruned: 540, elapsed_ms: 19 },
  { schema_version: V, run_id: "R-001", explored: 1_284, pruned: 1_101, elapsed_ms: 42 },
];

export const evidence: Evidence[] = [
  { schema_version: V, evidence_id: "SYN-EV-201", run_id: "SYN-R-002", transaction_ids: ["TX-0003", "TX-0005", "TX-0006", "TX-0011", "TX-0012"], observed_at: "2026-01-01T10:40:00Z" },
  { schema_version: V, evidence_id: "EV-001", run_id: "R-001", transaction_ids: ["TX-0003", "TX-0005", "TX-0006"], observed_at: "2026-01-01T10:14:00Z" },
  { schema_version: V, evidence_id: "EV-002", run_id: "R-001", transaction_ids: ["TX-0011", "TX-0012"], observed_at: "2026-01-01T10:33:00Z" },
  { schema_version: V, evidence_id: "EV-003", run_id: "R-001", transaction_ids: ["TX-0015"], observed_at: "2026-01-01T10:52:00Z" },
  { schema_version: V, evidence_id: "EV-004", run_id: "R-001", transaction_ids: ["TX-0007", "TX-0010", "TX-0016"], observed_at: "2026-01-01T10:55:00Z" },
  // EV-005 is intentionally referenced but missing, to exercise the "unresolved reference" state.
];

export const bystanderAssessments: BystanderAssessment[] = [
  {
    schema_version: V,
    account_id: "M",
    run_id: "R-001",
    evidence_ids: ["EV-001", "EV-005"],
    exposure_minor: rs(2_000),
    currency: INR,
    review_required: true,
  },
];

export const explanations: Explanation[] = [
  {
    schema_version: V,
    case_id: "CASE-001",
    evidence_ids: ["EV-001", "EV-002", "EV-003"],
    text: "Fixture text: funds received by B were split across C and D within minutes and re-merged at E before exiting via F.",
  },
];

export const timelines: Timeline[] = [
  { schema_version: V, ring_id: "SYN-C1", snapshot_ids: ["S1", "S2", "S3"] },
  { schema_version: V, ring_id: "SYN-C2", snapshot_ids: ["S2", "S3"] },
];

export const emergences: Emergence[] = [
  { schema_version: V, ring_id: "SYN-C1", estimated_at: "2026-01-01T10:00:00Z", detected_at: "2026-01-01T10:40:00Z" },
];

export const fingerprints: Fingerprint[] = [
  { schema_version: V, ring_id: "SYN-C1", snapshot_id: "S3", descriptor_version: "fixture-desc-0", vector: [0.8, 0.2, 0.65, 0.4, 0.9] },
  { schema_version: V, ring_id: "SYN-C2", snapshot_id: "S3", descriptor_version: "fixture-desc-0", vector: [0.7, 0.3, 0.55, 0.35, 0.6] },
];

export const networkLinks: NetworkLink[] = [
  { schema_version: V, source_ring_id: "SYN-C2", target_ring_id: "SYN-C1", kind: "observed_transfer", evidence_ids: ["EV-004"] },
  { schema_version: V, source_ring_id: "SYN-C1", target_ring_id: "SYN-C2", kind: "similarity", evidence_ids: [] },
];

/**
 * SYNTHETIC report for CASE-001 only, so the report route has something to
 * pass on. investigation/report has no ID field, so the summary carries the
 * label, and it says nothing else. CASE-002 has no report.
 */
export const reports: Report[] = [
  {
    schema_version: V,
    case_id: "CASE-001",
    evidence_ids: ["EV-001", "EV-002", "EV-003", "SYN-EV-201"],
    summary: "SYNTHETIC fixture report, not produced by the report pipeline",
    generated_at: "2026-01-01T11:05:00Z",
  },
];

/** Withheld truth. Only the Lab's evaluation mode loads it, through DataSource.getGroundTruth. */
export const groundTruth: GroundTruth = {
  schema_version: V,
  scenario_id: "SCN-layered-01",
  ring_ids: ["SYN-C1", "SYN-C2"],
  transaction_ids: ["TX-0003", "TX-0005", "TX-0006", "TX-0011", "TX-0012", "TX-0015", "TX-0007", "TX-0010", "TX-0016"],
};
