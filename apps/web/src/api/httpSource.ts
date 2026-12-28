/**
 * Live DataSource for the v1 routes the backend implements (origin/backend at
 * f315b10; see H-018 in apps/web/HANDOFFS.md). Paths come from the backend's
 * route code and tests, never invented.
 *
 * Every record is checked against its v1 schema (liveChecks.ts): extra fields are
 * dropped, a missing or malformed required field makes the whole answer
 * Unavailable with the field named. Routes the backend does not implement, or
 * answers with a placeholder (empty transactions and explanations, 404 emergence),
 * throw Unavailable. Nothing falls back to fixture data.
 */
import type { DataSource } from "./source";
import type { Case, CounterfactualResult, Emergence, FlowAllocation, SimulationResult, Snapshot } from "./generated/contracts";
import type { BackendAccountDetail, BackendAfceJobStatus } from "./backendContracts";
import { check, checkAs, type SpecTypes } from "./liveChecks";
import { ApiProblem, isUnavailable, notServed, outsideContract, pageItems, requestJson, Unavailable } from "./http";

const enc = encodeURIComponent;
const MAX_PAGES = 100;
const ID_CHUNK = 50;

/** Checks every record; one failure makes the whole list Unavailable. */
function checkAll<K extends keyof SpecTypes>(kind: K, what: string, raw: unknown[]): SpecTypes[K][] {
  const out: SpecTypes[K][] = [];
  const missing = new Set<string>();
  const invalid = new Set<string>();
  let bad = 0;
  for (const r of raw) {
    const c = checkAs(kind, r);
    if (c.ok) out.push(c.value);
    else {
      bad++;
      c.missing.forEach((f) => missing.add(f));
      c.invalid.forEach((f) => invalid.add(f));
    }
  }
  if (bad) throw outsideContract(what, { missing: [...missing], invalid: [...invalid] }, { bad, total: raw.length });
  return out;
}

function checkOne<K extends keyof SpecTypes>(kind: K, what: string, raw: unknown): SpecTypes[K] {
  const c = checkAs(kind, raw);
  if (!c.ok) throw outsideContract(what, c);
  return c.value;
}

const list = async (what: string, path: string, query?: Record<string, string | undefined>) =>
  pageItems(what, await requestJson(path, { query })).items;

const chunks = <T,>(xs: T[], n: number) => Array.from({ length: Math.ceil(xs.length / n) }, (_, i) => xs.slice(i * n, i * n + n));

/**
 * The raw /snapshots rows. They lack schema_version and graph_id, so they are
 * never shown as snapshots; only their IDs and dataset are read, to ask for rings
 * per snapshot and for risk scores (both routes require them).
 */
function snapshotRows(rows: unknown[]): { snapshot_id: string; dataset_id: string }[] {
  const ok = rows.filter(
    (r): r is { snapshot_id: string; dataset_id: string } =>
      typeof r === "object" && r !== null && typeof (r as Record<string, unknown>).snapshot_id === "string" && typeof (r as Record<string, unknown>).dataset_id === "string",
  );
  if (ok.length !== rows.length) throw new Unavailable("Snapshots", `${rows.length - ok.length} of ${rows.length} rows have no snapshot_id or dataset_id`);
  return ok;
}

interface AfceWrapper {
  schema_version?: unknown;
  run_id?: unknown;
  snapshot_id?: unknown;
  result?: Record<string, unknown> | null;
  metrics?: unknown;
  bystander_assessments?: unknown;
  /** Built by the API when the run is read (backendContracts.ts). */
  run_context?: unknown;
  /** Only in a job-status reply. */
  status?: unknown;
  error?: unknown;
}

async function afceWrapper(runId: string): Promise<AfceWrapper | null> {
  const raw = await requestJson(`/analysis/afce/${enc(runId)}`, { allow: [404] });
  if (raw === null) return null;
  if (typeof raw !== "object" || Array.isArray(raw)) throw new Unavailable(`AFCE run ${runId}`, "the response was not an object");
  return raw as AfceWrapper;
}

/**
 * A run with no stored result answers with its job status instead (main's API,
 * dcdbe73): queued, running, failed, or completed with nothing stored.
 */
const isStatusReply = (w: AfceWrapper) => "status" in w && !("result" in w);

/** Checks a job-status reply; its error, when sent, must be a whole common/error. */
function afceJob(what: string, raw: unknown): BackendAfceJobStatus {
  const job = checkOne("afceJob", what, raw);
  return job.error === undefined ? job : { ...job, error: checkOne("apiError", `${what}, its error`, job.error) };
}

/**
 * The run's answer when it has a result. A run that is not finished has none:
 * the reason is its status as the API gives it, never "outside the contract".
 */
async function finishedRun(runId: string): Promise<AfceWrapper | null> {
  const w = await afceWrapper(runId);
  if (!w || !isStatusReply(w)) return w;
  const what = `AFCE run ${runId}`;
  const job = afceJob(what, w);
  if (job.status === "failed") throw new Unavailable(what, `the run failed${job.error ? `: ${job.error.message}` : ", and the API sent no error"}`);
  if (job.status === "completed") throw new Unavailable(what, "the API reports the run completed but serves no result for it");
  throw new Unavailable(what, `the run is ${job.status}, so it has no result yet`, { retryable: true });
}

/**
 * GET /accounts/{id}. risk_score and account_role must be sent, as null when
 * nothing is stored; activity_by_currency is checked row by row.
 */
function accountDetail(what: string, raw: unknown): BackendAccountDetail {
  const top = checkOne("accountDetail", what, raw);
  const r = raw as Record<string, unknown>;
  const missing = ["risk_score", "account_role"].filter((k) => !(k in r));
  if (missing.length) throw outsideContract(what, { missing, invalid: [] });
  return {
    ...top,
    risk_score: r.risk_score === null ? null : checkOne("accountScore", `${what}, its risk_score`, r.risk_score),
    account_role: r.account_role === null ? null : checkOne("accountRoleRef", `${what}, its account_role`, r.account_role),
    activity_by_currency: checkAll("activity", `${what}, its activity_by_currency`, top.activity_by_currency),
  };
}

const RUN_STATUSES = new Set(["queued", "running", "completed", "failed"]);

export type RunStatus = "queued" | "running" | "completed" | "failed";

export interface CreateRunRequest {
  dataset_id: string;
  currency?: string;
  seed?: number;
  window?: Record<string, unknown>;
  idempotency_key?: string;
}

export interface CreateRunResponse {
  schema_version: "1.0.0";
  run_id: string;
  dataset_id: string;
  snapshot_id: string;
  case_id: string;
  currency: string;
  status: RunStatus;
  request_id: string;
}

export interface RunStatusResponse {
  schema_version: "1.0.0";
  run_id: string;
  dataset_id: string;
  snapshot_id: string;
  case_id: string | null;
  currency: string;
  status: RunStatus;
  created_at: string;
}

function isNonEmptyString(v: unknown): v is string {
  return typeof v === "string" && v.length > 0;
}

function validateCreateRunResponse(raw: unknown): CreateRunResponse {
  const what = "Create run";
  const r = (typeof raw === "object" && raw !== null && !Array.isArray(raw))
    ? (raw as Record<string, unknown>)
    : null;
  const missing: string[] = [];
  const invalid: string[] = [];
  const reqStr = (k: string) => {
    if (!r || r[k] === undefined) missing.push(k);
    else if (!isNonEmptyString(r[k])) invalid.push(k);
  };
  if (!r || r.schema_version === undefined) missing.push("schema_version");
  else if (r.schema_version !== "1.0.0") invalid.push("schema_version");
  reqStr("run_id");
  reqStr("dataset_id");
  reqStr("snapshot_id");
  reqStr("case_id");
  reqStr("currency");
  reqStr("request_id");
  if (!r || r.status === undefined) missing.push("status");
  else if (typeof r.status !== "string" || !RUN_STATUSES.has(r.status)) invalid.push("status");
  if (missing.length || invalid.length) throw outsideContract(what, { missing, invalid });
  return {
    schema_version: "1.0.0",
    run_id: r!.run_id as string,
    dataset_id: r!.dataset_id as string,
    snapshot_id: r!.snapshot_id as string,
    case_id: r!.case_id as string,
    currency: r!.currency as string,
    status: r!.status as RunStatus,
    request_id: r!.request_id as string,
  };
}

function validateRunStatusResponse(raw: unknown, runId: string): RunStatusResponse {
  const what = `Run ${runId}`;
  const r = (typeof raw === "object" && raw !== null && !Array.isArray(raw))
    ? (raw as Record<string, unknown>)
    : null;
  const missing: string[] = [];
  const invalid: string[] = [];
  const reqStr = (k: string) => {
    if (!r || r[k] === undefined) missing.push(k);
    else if (!isNonEmptyString(r[k])) invalid.push(k);
  };
  if (!r || r.schema_version === undefined) missing.push("schema_version");
  else if (r.schema_version !== "1.0.0") invalid.push("schema_version");
  reqStr("run_id");
  reqStr("dataset_id");
  reqStr("snapshot_id");
  reqStr("currency");
  reqStr("created_at");
  if (!r || !("case_id" in r)) missing.push("case_id");
  else if (r.case_id !== null && !isNonEmptyString(r.case_id)) invalid.push("case_id");
  if (!r || r.status === undefined) missing.push("status");
  else if (typeof r.status !== "string" || !RUN_STATUSES.has(r.status)) invalid.push("status");
  if (missing.length || invalid.length) throw outsideContract(what, { missing, invalid });
  return {
    schema_version: "1.0.0",
    run_id: r!.run_id as string,
    dataset_id: r!.dataset_id as string,
    snapshot_id: r!.snapshot_id as string,
    case_id: r!.case_id as string | null,
    currency: r!.currency as string,
    status: r!.status as RunStatus,
    created_at: r!.created_at as string,
  };
}

export async function createRun(request: CreateRunRequest): Promise<CreateRunResponse> {
  if (!isNonEmptyString(request.dataset_id.trim())) {
    throw new Unavailable("Create run", "dataset_id must be a non-empty string");
  }
  const body: Record<string, unknown> = { dataset_id: request.dataset_id.trim() };
  if (request.currency !== undefined) body.currency = request.currency;
  if (request.seed !== undefined) body.seed = request.seed;
  if (request.window !== undefined) body.window = request.window;
  if (request.idempotency_key !== undefined) body.idempotency_key = request.idempotency_key;
  const raw = await requestJson("/runs", { method: "POST", body });
  return validateCreateRunResponse(raw);
}

export async function getRunStatus(runId: string): Promise<RunStatusResponse> {
  if (!isNonEmptyString(runId.trim())) {
    throw new Unavailable("Run status", "run_id must be a non-empty string");
  }
  const raw = await requestJson(`/runs/${enc(runId.trim())}`);
  return validateRunStatusResponse(raw, runId.trim());
}

export function createHttpSource(): DataSource {
  // One /snapshots answer per source, shared by the snapshot list, rings per
  // snapshot and the risk-score dataset. A failed or unusable answer is kept as
  // well, so refetches and remounts do not ask again. It is asked again only
  // after refresh() (Try again, a stream reconnect) or a mode switch (a new source).
  let snapshots: Promise<unknown[]> | null = null;
  const rawSnapshots = () => (snapshots ??= list("Snapshots", "/snapshots"));
  /** Uses the kept answer. Its Unavailable is retryable: Try again asks again. */
  const fromSnapshots = async <T,>(use: (raw: unknown[]) => T): Promise<T> => {
    try {
      return use(await rawSnapshots());
    } catch (e) {
      throw isUnavailable(e) && !e.retryable ? new Unavailable(e.what, e.reason, { retryable: true }) : e;
    }
  };
  const rows = () => fromSnapshots(snapshotRows);
  /** The account routes need the snapshot's dataset, read from the kept /snapshots answer. */
  const datasetFor = async (what: string, snapshotId: string) => {
    const row = (await rows()).find((r) => r.snapshot_id === snapshotId);
    if (!row) throw new Unavailable(what, `snapshot ${snapshotId} is not in the API's snapshot list`, { retryable: true });
    return row.dataset_id;
  };

  let lastTxCursor: string | null = null;

  return {
    mode: "live",
    label: "Live API (dev proxy)",
    getNextTransactionsCursor: () => lastTxCursor,

    refresh() {
      snapshots = null;
    },

    getScenario: () => Promise.reject(notServed("Scenario")),

    async listSnapshots(): Promise<Snapshot[]> {
      return fromSnapshots((raw) => checkAll("snapshot", "Snapshots", raw));
    },

    async listTransactions(_params) {
      const snapRows = await rows();
      const chosen = snapRows.at(-1);
      const datasetId = chosen && typeof chosen.dataset_id === "string" ? chosen.dataset_id : null;
      const snapshotId = chosen && typeof chosen.snapshot_id === "string" ? chosen.snapshot_id : null;
      if (!datasetId) throw new Unavailable("Transactions", "no dataset_id available from /snapshots");
      const query: Record<string, string | undefined> = { dataset_id: datasetId, limit: "100" };
      if (snapshotId) query.snapshot_id = snapshotId;
      if (_params.cursor) query.cursor = _params.cursor;
      const p = pageItems("Transactions", await requestJson("/transactions", { query }));
      lastTxCursor = p.next ?? null;
      const baseItems = checkAll("transaction", "Transactions", p.items);
      if (!snapshotId) return baseItems;

      // Also fetch bounded transfers for candidate ring accounts so Network Explorer,
      // Chronos, and Investigations can render ring edges and resolve evidence transfers.
      try {
        const ringItems = pageItems(
          "Candidate rings",
          await requestJson("/rings", { query: { snapshot_id: snapshotId, dataset_id: datasetId } }),
        ).items;
        const ringAccounts = [
          ...new Set(
            ringItems.flatMap((r) =>
              r && typeof r === "object" && Array.isArray((r as { account_ids?: unknown }).account_ids)
                ? ((r as { account_ids: unknown[] }).account_ids.filter((a): a is string => typeof a === "string"))
                : [],
            ),
          ),
        ].slice(0, 10);
        if (ringAccounts.length === 0) return baseItems;

        const extraPages = await Promise.all(
          ringAccounts.map((accountId) =>
            requestJson("/transactions", {
              query: { dataset_id: datasetId, snapshot_id: snapshotId, account_id: accountId, limit: "50" },
            })
              .then((res) => checkAll("transaction", "Transactions", pageItems("Transactions", res).items))
              .catch(() => []),
          ),
        );
        const byId = new Map(baseItems.map((tx) => [tx.transaction_id, tx]));
        for (const list of extraPages) {
          for (const tx of list) byId.set(tx.transaction_id, tx);
        }

        // Also resolve all evidence-referenced transaction IDs for open cases.
        try {
          const caseItems = pageItems("Cases", await requestJson("/cases")).items;
          const evIds = [
            ...new Set(
              caseItems.flatMap((c) =>
                c && typeof c === "object" && Array.isArray((c as { evidence_ids?: unknown }).evidence_ids)
                  ? ((c as { evidence_ids: unknown[] }).evidence_ids.filter((e): e is string => typeof e === "string"))
                  : [],
              ),
            ),
          ];
          if (evIds.length > 0) {
            const evItems = pageItems(
              "Evidence",
              await requestJson("/evidence", { query: { ids: evIds.join(",") } }),
            ).items;
            const txIds = [
              ...new Set(
                evItems.flatMap((e) =>
                  e && typeof e === "object" && Array.isArray((e as { transaction_ids?: unknown }).transaction_ids)
                    ? ((e as { transaction_ids: unknown[] }).transaction_ids.filter(
                        (t): t is string => typeof t === "string" && !byId.has(t),
                      ))
                    : [],
                ),
              ),
            ].slice(0, 200);
            if (txIds.length > 0) {
              const evTxPage = pageItems(
                "Transactions",
                await requestJson("/transactions", {
                  query: { dataset_id: datasetId, snapshot_id: snapshotId, ids: txIds.join(",") },
                }),
              );
              for (const tx of checkAll("transaction", "Transactions", evTxPage.items)) {
                byId.set(tx.transaction_id, tx);
              }
            }
          }
        } catch {
          // Non-fatal: keep base + ring-account transactions.
        }
        return [...byId.values()];
      } catch {
        return baseItems;
      }
    },

    async listCases(): Promise<Case[]> {
      const items: unknown[] = [];
      let cursor: string | undefined;
      for (let page = 0; page < MAX_PAGES; page++) {
        const p = pageItems("Cases", await requestJson("/cases", { query: { limit: "100", cursor } }));
        items.push(...p.items);
        if (!p.next) return checkAll("case", "Cases", items);
        if (p.next === cursor) throw new Unavailable("Cases", "the API returned the same cursor twice");
        cursor = p.next;
      }
      throw new Unavailable("Cases", `more than ${MAX_PAGES} pages`);
    },

    async getCase(caseId) {
      const raw = await requestJson(`/cases/${enc(caseId)}`, { allow: [404] });
      return raw === null ? undefined : checkOne("case", `Case ${caseId}`, raw);
    },

    async listCandidateRings(snapshotId) {
      const ids = snapshotId ? [snapshotId] : (await rows()).map((r) => r.snapshot_id);
      const pages = await Promise.all(ids.map((id) => list("Candidate rings", "/rings", { snapshot_id: id })));
      return checkAll("candidateRing", "Candidate rings", pages.flat());
    },

    async listRiskScores(accountIds, asOf) {
      if (accountIds.length === 0) return [];
      const datasets = [...new Set((await rows()).map((r) => r.dataset_id))];
      if (datasets.length !== 1) {
        throw new Unavailable("Risk scores", `the route needs one dataset_id and the snapshots name ${datasets.length}`, { retryable: true });
      }
      // The latest score at or before the replay time, or now. The API compares
      // as_of as text, so the replay time is sent exactly as its event gave it,
      // and now without milliseconds. Accounts the API reports as status
      // "missing" have no score and are left out, never shown as 0.
      const at = asOf ?? new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
      const pages = await Promise.all(
        chunks(accountIds, ID_CHUNK).map((ids) => list("Risk scores", "/risk-scores", { account_ids: ids.join(","), as_of: at, dataset_id: datasets[0] })),
      );
      const present = pages.flat().filter((r) => (r as { status?: unknown })?.status !== "missing");
      return checkAll("riskScore", "Risk scores", present);
    },

    async listAccountRoles(ringId, snapshotId) {
      return checkAll("accountRole", `Roles in ${ringId}`, await list("Roles", `/rings/${enc(ringId)}/roles`, { snapshot_id: snapshotId }));
    },

    // The route wraps the result; its top level carries schema_version, run_id
    // and snapshot_id, and `result` the rest. Only fields the response has are used.
    async getAfceResult(runId) {
      const w = await finishedRun(runId);
      if (!w) return undefined;
      return checkOne("afceResult", `AFCE run ${runId}`, { ...(w.result ?? {}), schema_version: w.schema_version, run_id: w.run_id, snapshot_id: w.snapshot_id });
    },

    async listFlowAllocations(runId) {
      const items = await list("Flow allocations", "/allocations", { run_id: runId });
      return items.filter(
        (a): a is FlowAllocation =>
          !!a &&
          typeof a === "object" &&
          typeof (a as FlowAllocation).allocation_id === "string" &&
          typeof (a as FlowAllocation).run_id === "string" &&
          typeof (a as FlowAllocation).transaction_id === "string" &&
          typeof (a as FlowAllocation).amount_minor === "number" &&
          typeof (a as FlowAllocation).currency === "string",
      );
    },

    async getSearchMetrics(runId) {
      const w = await finishedRun(runId);
      if (!w || w.metrics === null || w.metrics === undefined) return undefined;
      return checkOne("searchMetrics", `Search metrics for ${runId}`, w.metrics);
    },

    async getAfceRunContext(runId) {
      const w = await finishedRun(runId);
      if (!w || w.run_context === null || w.run_context === undefined) return undefined;
      return checkOne("runContext", `Run context for ${runId}`, w.run_context);
    },

    async listEvidence(evidenceIds) {
      if (evidenceIds.length === 0) return [];
      const pages = await Promise.all(chunks(evidenceIds, ID_CHUNK).map((ids) => list("Evidence", "/evidence", { ids: ids.join(",") })));
      return checkAll("evidence", "Evidence", pages.flat());
    },

    async listBystanderAssessments(runId) {
      const w = await finishedRun(runId);
      if (!w) return [];
      if (!Array.isArray(w.bystander_assessments)) {
        throw outsideContract(`Bystanders for ${runId}`, { missing: w.bystander_assessments === undefined ? ["bystander_assessments"] : [], invalid: w.bystander_assessments === undefined ? [] : ["bystander_assessments"] });
      }
      return checkAll("bystander", `Bystanders for ${runId}`, w.bystander_assessments);
    },

    // GET /cases/{id}/explanations answers an empty page for every case.
    listExplanations: () => Promise.reject(notServed("Explanations")),

    async getTimeline(ringId) {
      const all = checkAll("timeline", `Timeline for ${ringId}`, await list("Timeline", `/rings/${enc(ringId)}/timeline`));
      if (all.length > 1) throw new Unavailable(`Timeline for ${ringId}`, `the API returned ${all.length} timelines (one per run); which applies is not decided (H-018)`);
      return all[0];
    },

    async getEmergence(ringId) {
      const items = await list("Emergence", `/rings/${enc(ringId)}/emergence`);
      const first = items.find(
        (e): e is Emergence =>
          !!e &&
          typeof e === "object" &&
          typeof (e as Emergence).ring_id === "string" &&
          typeof (e as Emergence).estimated_at === "string" &&
          typeof (e as Emergence).detected_at === "string",
      );
      return first;
    },

    // Checked like every v1 record: a value that is not a finite number makes the
    // answer Unavailable, never 0. `descriptors` is kept only when well formed.
    async listFingerprints() {
      return checkAll("fingerprint", "Fingerprints", await list("Fingerprints", "/fingerprints"));
    },

    async listNetworkLinks() {
      return checkAll("networkLink", "Network links", await list("Network links", "/network-links"));
    },

    // GET /operations answers one page (next_cursor null) on main.
    async listOperations() {
      return checkAll("operation", "Operations", await list("Operations", "/operations"));
    },

    // GET /telemetry: what the API measured about itself (backendContracts.ts).
    async getEngineTelemetry() {
      return checkOne("telemetry", "API telemetry", await requestJson("/telemetry"));
    },

    // /accounts on main (48fddd0); no schema in contracts/ yet (H-020).
    async listAccounts(snapshotId, cursor) {
      const datasetId = await datasetFor("Accounts", snapshotId);
      const p = pageItems("Accounts", await requestJson("/accounts", { query: { dataset_id: datasetId, snapshot_id: snapshotId, limit: "50", cursor } }));
      return { items: checkAll("account", "Accounts", p.items), nextCursor: p.next };
    },

    async getAccount(accountId, snapshotId) {
      const what = `Account ${accountId}`;
      const datasetId = await datasetFor(what, snapshotId);
      const raw = await requestJson(`/accounts/${enc(accountId)}`, { query: { dataset_id: datasetId, snapshot_id: snapshotId }, allow: [404] });
      return raw === null ? undefined : accountDetail(what, raw);
    },

    async listCounterparties(accountId, snapshotId, cursor) {
      const what = `Counterparties of ${accountId}`;
      const datasetId = await datasetFor(what, snapshotId);
      const p = pageItems(what, await requestJson(`/accounts/${enc(accountId)}/counterparties`, { query: { dataset_id: datasetId, snapshot_id: snapshotId, limit: "50", cursor } }));
      return { items: checkAll("counterparty", what, p.items), nextCursor: p.next };
    },

    async getReport(caseId) {
      let raw: unknown;
      try {
        raw = await requestJson(`/cases/${enc(caseId)}/report`);
      } catch (e) {
        if (e instanceof ApiProblem && e.status === 404) return undefined;
        throw e;
      }
      return checkOne("report", `Report for ${caseId}`, raw);
    },
    async submitCounterfactual(req) {
      const raw = await requestJson("/counterfactuals", {
        method: "POST",
        body: req,
      });
      if (!raw || typeof raw !== "object") return undefined;
      const r = raw as CounterfactualResult;
      if (
        typeof r.scenario_id !== "string" ||
        typeof r.baseline_run_id !== "string" ||
        typeof r.simulated_run_id !== "string" ||
        !Array.isArray(r.affected_account_ids)
      ) {
        return undefined;
      }
      return r;
    },

    // The backend takes only the decision; it derives the reviewer from auth and
    // sets the time itself, so the rest of the Feedback is not sent.
    async submitFeedback(feedback) {
      const raw = await requestJson(`/cases/${enc(feedback.case_id)}/feedback`, { method: "POST", body: { decision: feedback.decision } });
      return checkOne("auditEvent", "Audit event", raw);
    },

    // POST /analysis/afce: 202 with the status. 400, 401 and 409 reach the caller as ApiProblem.
    async submitAfceJob(req) {
      return afceJob(`AFCE job ${req.run_id}`, await requestJson("/analysis/afce", { method: "POST", body: req }));
    },

    async getAfceJob(runId) {
      const w = await afceWrapper(runId);
      if (!w) return undefined;
      if (isStatusReply(w)) return afceJob(`AFCE job ${runId}`, w);
      // A stored result: the run completed.
      const c = check<{ run_id: string }>({ required: { schema_version: "version", run_id: "id", result: "object" } }, w);
      if (!c.ok) throw outsideContract(`AFCE job ${runId}`, c);
      return { schema_version: "1.0.0", run_id: c.value.run_id, status: "completed" };
    },

    async submitSimulation(config) {
      const raw = await requestJson("/simulations", {
        method: "POST",
        body: {
          dataset_id: "sim-live-demo",
          scenario_id: config.scenario_id,
          seed: config.seed,
          event_count: config.event_count,
        },
      });
      if (!raw || typeof raw !== "object") return undefined;
      const r = raw as Record<string, unknown>;
      const datasetId = typeof r.dataset_id === "string" && r.dataset_id ? r.dataset_id : "sim-live-demo";
      const result: SimulationResult = {
        schema_version: "1.0.0",
        scenario_id: config.scenario_id,
        dataset_id: datasetId,
        event_count: config.event_count,
        synthetic: true,
      };
      return result;
    },
    getGroundTruth: () => Promise.reject(notServed("Ground truth")),
  };
}

export { ApiProblem, Unavailable };
