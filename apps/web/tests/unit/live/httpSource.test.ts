import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createHttpSource } from "@/api/httpSource";
import { ApiProblem, Unavailable } from "@/api/http";
import { check } from "@/api/liveChecks";
import { retryOnce } from "@/app/providers";
import * as B from "./backendShapes";

type Route = (url: URL, init?: RequestInit) => Response | Promise<Response>;
let routes: Record<string, Route>;
let calls: { url: URL; init?: RequestInit }[];

// A new source per test: each keeps its own /snapshots answer.
let src = createHttpSource();
beforeEach(() => {
  src = createHttpSource();
  calls = [];
  routes = {};
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(input, "http://localhost");
      calls.push({ url, init });
      const route = routes[url.pathname];
      return route ? route(url, init) : B.json(B.apiError("not_found", `Route '${url.pathname}' not found`), 404);
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

const snapshotCalls = () => calls.filter((c) => c.url.pathname === "/api/v1/snapshots").length;
const reason = async (p: Promise<unknown>) => {
  const e = await p.then(() => null, (err: unknown) => err);
  expect(e).toBeInstanceOf(Unavailable);
  return (e as Unavailable).reason;
};

describe("contract checks", () => {
  it("drops extra fields and names missing and malformed ones", () => {
    const spec = { required: { schema_version: "version", id: "id", score: "unit", ids: "ids" } } as const;
    expect(check(spec, { schema_version: "1.0.0", id: "X", score: 0.5, ids: ["a"], extra: 1 })).toEqual({ ok: true, value: { schema_version: "1.0.0", id: "X", score: 0.5, ids: ["a"] } });
    expect(check(spec, { id: "", score: 2, ids: ["a", "a"] })).toEqual({ ok: false, missing: ["schema_version"], invalid: ["id", "score", "ids"] });
  });
});

describe("live source on the backend's real shapes", () => {
  it("pages through cases and keeps run_id", async () => {
    routes["/api/v1/cases"] = (url) =>
      url.searchParams.get("cursor") === "c2" ? B.json(B.page([B.caseRow("SYN-C2")])) : B.json(B.page([B.caseRow("SYN-C1", "SYN-RUN1")], "c2"));
    const cases = await src.listCases();
    expect(cases.map((c) => c.case_id)).toEqual(["SYN-C1", "SYN-C2"]);
    expect(cases[0]).toMatchObject({ run_id: "SYN-RUN1" });
    expect(calls.map((c) => c.url.search)).toEqual(["?limit=100", "?limit=100&cursor=c2"]);
  });

  it("shows snapshots as Unavailable and names the missing fields", async () => {
    routes["/api/v1/snapshots"] = () => B.json(B.page([B.snapshotRow("SYN-S1"), B.snapshotRow("SYN-S2")]));
    expect(await reason(src.listSnapshots())).toBe("2 of 2 records missing schema_version, graph_id (outside the v1 contract, H-018)");
  });

  it("asks for rings per snapshot ID and drops the extra fields", async () => {
    routes["/api/v1/snapshots"] = () => B.json(B.page([B.snapshotRow("SYN-S1"), B.snapshotRow("SYN-S2")]));
    routes["/api/v1/rings"] = (url) => B.json(B.page([B.ringRow(`R-${url.searchParams.get("snapshot_id")}`, url.searchParams.get("snapshot_id")!)]));
    const rings = await src.listCandidateRings();
    expect(rings.map((r) => r.ring_id)).toEqual(["R-SYN-S1", "R-SYN-S2"]);
    expect(Object.keys(rings[0]!).sort()).toEqual(["account_ids", "ring_id", "schema_version", "score", "snapshot_id"]);
  });

  it("leaves out accounts the API reports as missing, never scoring them 0", async () => {
    routes["/api/v1/snapshots"] = () => B.json(B.page([B.snapshotRow("SYN-S1")]));
    routes["/api/v1/risk-scores"] = (url) => B.json(B.page([B.scorePresent("SYN-A1"), B.scoreMissing("SYN-A2", url.searchParams.get("as_of")!)]));
    const scores = await src.listRiskScores(["SYN-A1", "SYN-A2"]);
    expect(scores).toEqual([{ schema_version: "1.0.0", score_id: "SYN-SC-SYN-A1", account_id: "SYN-A1", score: 0.6, model_version: "syn-model-1", as_of: "2026-01-01T10:00:00Z" }]);
    const q = calls.find((c) => c.url.pathname.endsWith("/risk-scores"))!.url.searchParams;
    expect(q.get("dataset_id")).toBe("SYN-D1");
    expect(q.get("account_ids")).toBe("SYN-A1,SYN-A2");
    expect(q.get("as_of")).toMatch(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/);
  });

  it("reports roles without schema_version as Unavailable", async () => {
    routes["/api/v1/rings/SYN-R1/roles"] = () => B.json(B.page([B.roleRow("SYN-A1")]));
    expect(await reason(src.listAccountRoles("SYN-R1", "SYN-S1"))).toBe("the response missing schema_version (outside the v1 contract, H-018)");
  });

  it("reads the AFCE result from the wrapper's own fields; metrics and bystanders lack fields", async () => {
    routes["/api/v1/analysis/afce/SYN-RUN1"] = () => B.json(B.afceWrapper("SYN-RUN1"));
    expect(await src.getAfceResult("SYN-RUN1")).toEqual({
      schema_version: "1.0.0",
      run_id: "SYN-RUN1",
      snapshot_id: "SYN-S1",
      allocation_ids: ["SYN-AL1"],
      evidence_ids: ["SYN-E1"],
      budget_exhausted: false,
    });
    expect(await reason(src.getSearchMetrics("SYN-RUN1"))).toBe("the response missing schema_version, run_id (outside the v1 contract, H-018)");
    expect(await reason(src.listBystanderAssessments("SYN-RUN1"))).toBe("the response missing schema_version, run_id (outside the v1 contract, H-018)");
  });

  it("treats a 404 as no record and null metrics as not measured", async () => {
    routes["/api/v1/analysis/afce/SYN-RUN2"] = () => B.json(B.afceWrapper("SYN-RUN2", false));
    expect(await src.getAfceResult("SYN-NONE")).toBeUndefined();
    expect(await src.getCase("SYN-NONE")).toBeUndefined();
    expect(await src.getSearchMetrics("SYN-RUN2")).toBeUndefined();
  });

  it("checks evidence and network links, dropping extra fields", async () => {
    routes["/api/v1/evidence"] = () => B.json(B.page([B.evidenceRow("SYN-E1")]));
    routes["/api/v1/network-links"] = () => B.json(B.page([B.linkRow("SYN-L1")]));
    expect(await src.listEvidence(["SYN-E1"])).toEqual([{ schema_version: "1.0.0", evidence_id: "SYN-E1", run_id: "SYN-RUN1", transaction_ids: ["SYN-T1"], observed_at: "2026-01-01T10:00:00Z" }]);
    expect(await src.listNetworkLinks()).toEqual([{ schema_version: "1.0.0", source_ring_id: "SYN-R1", target_ring_id: "SYN-R2", kind: "shared_identifier", evidence_ids: ["SYN-E1"] }]);
  });

  it("checks operations as supplied, dropping extra fields, and names a malformed one", async () => {
    routes["/api/v1/operations"] = () => B.json(B.page([B.operationRow("SYN-OP1")]));
    expect(await src.listOperations()).toEqual([
      { schema_version: "1.0.0", operation_id: "SYN-OP1", dataset_id: "SYN-D1", snapshot_id: "SYN-S1", run_id: "SYN-RUN1", ring_ids: ["SYN-R1", "SYN-R2"], evidence_ids: ["SYN-E1"] },
    ]);
    routes["/api/v1/operations"] = () => B.json(B.page([]));
    expect(await src.listOperations()).toEqual([]);
    routes["/api/v1/operations"] = () => B.json(B.page([{ ...B.operationRow("SYN-OP2"), ring_ids: ["SYN-R1", "SYN-R1"], evidence_ids: undefined }]));
    expect(await reason(src.listOperations())).toBe("the response missing evidence_ids; invalid ring_ids (outside the v1 contract, H-018)");
  });

  it("posts an AFCE job as given and returns the status the API answers", async () => {
    routes["/api/v1/analysis/afce"] = () => B.json(B.afceJobQueued("LAB-1"), 202);
    const req = { schema_version: "1.0.0" as const, run_id: "LAB-1", snapshot_id: "SYN-S1", ring_id: "SYN-R1", seed_transaction_ids: ["SYN-T1"], max_states: 10, dataset_id: "SYN-D1" };
    expect(await src.submitAfceJob(req)).toEqual({ schema_version: "1.0.0", run_id: "LAB-1", status: "queued" });
    expect(calls[0]!.init!.method).toBe("POST");
    expect(JSON.parse(calls[0]!.init!.body as string)).toEqual(req);
  });

  it("passes a refused AFCE job on with the API's code and message", async () => {
    routes["/api/v1/analysis/afce"] = () =>
      B.json({ ...B.apiError("invalid_request", "'max_states' must be an integer >= 1"), request_id: "req-1" }, 400);
    const e = (await src
      .submitAfceJob({ schema_version: "1.0.0", run_id: "LAB-2", snapshot_id: "S", ring_id: "R", seed_transaction_ids: ["T"], max_states: 1 })
      .catch((x: unknown) => x)) as ApiProblem;
    expect(e).toBeInstanceOf(ApiProblem);
    expect(e.message).toBe("HTTP 400 · invalid_request · 'max_states' must be an integer >= 1");
  });

  it("reads an AFCE job's status as the API gives it: queued, failed with its error, completed, no such run", async () => {
    routes["/api/v1/analysis/afce/LAB-Q"] = () => B.json(B.afceJobStatus("LAB-Q", "queued"), 202);
    routes["/api/v1/analysis/afce/LAB-F"] = () => B.json(B.afceJobStatus("LAB-F", "failed", "runner failed: no runner"));
    routes["/api/v1/analysis/afce/LAB-C"] = () => B.json(B.afceJobStatus("LAB-C", "completed"));
    routes["/api/v1/analysis/afce/SYN-RUN1"] = () => B.json(B.afceWrapper("SYN-RUN1"));
    expect(await src.getAfceJob("LAB-Q")).toEqual({ schema_version: "1.0.0", run_id: "LAB-Q", status: "queued" });
    expect(await src.getAfceJob("LAB-F")).toEqual({
      schema_version: "1.0.0",
      run_id: "LAB-F",
      status: "failed",
      error: { schema_version: "1.0.0", code: "analysis_failed", message: "runner failed: no runner", request_id: "req-000000000002" },
    });
    expect(await src.getAfceJob("LAB-C")).toMatchObject({ status: "completed" });
    // A stored result answers instead of a status: the run completed.
    expect(await src.getAfceJob("SYN-RUN1")).toEqual({ schema_version: "1.0.0", run_id: "SYN-RUN1", status: "completed" });
    expect(await src.getAfceJob("LAB-NONE")).toBeUndefined();
  });

  it("names a job status outside what the API documents, filling nothing in", async () => {
    routes["/api/v1/analysis/afce/LAB-X"] = () => B.json({ schema_version: "1.0.0", run_id: "LAB-X", status: "paused" }, 202);
    routes["/api/v1/analysis/afce/LAB-E"] = () => B.json({ ...B.afceJobStatus("LAB-E", "failed"), error: { code: "analysis_failed" } });
    expect(await reason(src.getAfceJob("LAB-X"))).toBe("the response invalid status (outside the v1 contract, H-018)");
    expect(await reason(src.getAfceJob("LAB-E"))).toBe("the response missing schema_version, message, request_id (outside the v1 contract, H-018)");
  });

  it("says why a run that is not finished has no result, instead of calling it outside the contract", async () => {
    routes["/api/v1/analysis/afce/LAB-R"] = () => B.json(B.afceJobStatus("LAB-R", "running"), 202);
    routes["/api/v1/analysis/afce/LAB-F"] = () => B.json(B.afceJobStatus("LAB-F", "failed", "runner failed: no runner"));
    routes["/api/v1/analysis/afce/LAB-C"] = () => B.json(B.afceJobStatus("LAB-C", "completed"));
    for (const p of [src.getAfceResult("LAB-R"), src.getSearchMetrics("LAB-R"), src.listBystanderAssessments("LAB-R")]) {
      expect(await reason(p)).toBe("the run is running, so it has no result yet");
    }
    expect(await reason(src.getAfceResult("LAB-F"))).toBe("the run failed: runner failed: no runner");
    expect(await reason(src.getAfceResult("LAB-C"))).toBe("the API reports the run completed but serves no result for it");
    const e = await src.getAfceResult("LAB-R").catch((x: unknown) => x);
    expect((e as Unavailable).retryable).toBe(true);
  });

  it("does not pick one of several timelines", async () => {
    routes["/api/v1/rings/SYN-R1/timeline"] = () => B.json(B.page([B.timelineRow("SYN-S1"), B.timelineRow("SYN-S2", "SYN-RUN2")]));
    expect(await reason(src.getTimeline("SYN-R1"))).toMatch(/returned 2 timelines/);
  });

  it("sends only the decision and returns the server's audit event", async () => {
    routes["/api/v1/cases/SYN-C1/feedback"] = () => B.json(B.auditEvent("SYN-C1"), 201);
    const ack = await src.submitFeedback({ schema_version: "1.0.0", case_id: "SYN-C1", decision: "approve", reviewed_at: "2026-01-01T10:00:00Z", reviewer_id: "" });
    expect(JSON.parse(calls[0]!.init!.body as string)).toEqual({ decision: "approve" });
    expect(calls[0]!.init!.method).toBe("POST");
    expect(ack.actor_id).toBe("SYN-REVIEWER");
  });

  it("passes the API's 401 on with its code and message, noting the missing request_id", async () => {
    routes["/api/v1/cases"] = () => B.json(B.apiError("unauthorized", "Missing x-test-reviewer-id header"), 401);
    const e = (await src.listCases().catch((x: unknown) => x)) as ApiProblem;
    expect(e).toBeInstanceOf(ApiProblem);
    expect(e.status).toBe(401);
    expect(e.code).toBe("unauthorized");
    expect(e.message).toBe("HTTP 401 · unauthorized · Missing x-test-reviewer-id header (error body missing request_id)");
  });

  it("serves nothing from the fixture for routes the backend lacks", async () => {
    for (const p of [src.getScenario(), src.listExplanations("x"), src.getGroundTruth("x")]) {
      expect(await reason(p)).toBe("not served by the API yet (awaiting Shrikar, H-018)");
    }
    expect(calls).toEqual([]);
  });

  it("asks the API for allocations, emergence and fingerprints, and gives its answer or its error, never the fixture", async () => {
    // No route is mocked, so each answers 404.
    for (const p of [src.listFlowAllocations("R-001"), src.getEmergence("SYN-C1"), src.listFingerprints()]) {
      await expect(p).rejects.toMatchObject({ status: 404 });
    }
    expect(calls.map((c) => c.url.pathname)).toEqual(["/api/v1/allocations", "/api/v1/rings/SYN-C1/emergence", "/api/v1/fingerprints"]);
    expect(calls[0]!.url.searchParams.get("run_id")).toBe("R-001");

    for (const path of ["/api/v1/allocations", "/api/v1/rings/SYN-C1/emergence", "/api/v1/fingerprints"]) routes[path] = () => B.json(B.page([]));
    expect(await src.listFlowAllocations("R-001")).toEqual([]);
    expect(await src.getEmergence("SYN-C1")).toBeUndefined();
    expect(await src.listFingerprints()).toEqual([]);
  });

  it("starts a simulation run and gives only what the API answered, with no simulation result", async () => {
    const config = { schema_version: "1.0.0", scenario_id: "SCN-typed", seed: 7, event_count: 999 } as const;
    routes["/api/v1/simulations"] = () => B.json(B.runStarted("run-1"), 202);
    expect(await src.startSimulationRun(config)).toEqual(B.runStarted("run-1"));
    expect(calls[0]!.init?.method).toBe("POST");
    expect(JSON.parse(String(calls[0]!.init?.body))).toEqual(config);

    routes["/api/v1/simulations/run-1"] = () => B.json(B.runStatus("run-1", "running"));
    expect(await src.getSimulationRun("run-1")).toMatchObject({ run_id: "run-1", status: "running" });
    expect(await src.getSimulationRun("run-none")).toBeUndefined();

    const asked = calls.length;
    expect(await reason(src.submitSimulation(config))).toContain("serves no simulation/simulation-result");
    expect(calls).toHaveLength(asked);

    routes["/api/v1/simulations"] = () => B.json({ schema_version: "1.0.0", status: "queued" }, 202);
    expect(await reason(src.startSimulationRun(config))).toContain("missing run_id, dataset_id");
  });

  it("fetches one bounded page of live transactions and validates against v1 schema", async () => {
    routes["/api/v1/snapshots"] = () => B.json(B.page([B.snapshotRow("SYN-S1")]));
    routes["/api/v1/transactions"] = () =>
      B.json(
        B.page([
          {
            schema_version: "1.0.0",
            dataset_id: "SYN-D1",
            transaction_id: "SYN-TX-1",
            source_account_id: "A",
            destination_account_id: "B",
            amount_minor: 500,
            currency: "USD",
            timestamp: "2026-01-01T10:00:00Z",
          },
        ], "next-cur"),
      );
    const txs = await src.listTransactions({});
    expect(txs).toHaveLength(1);
    expect(txs[0]!.transaction_id).toBe("SYN-TX-1");
    const txCall = calls.find((c) => c.url.pathname === "/api/v1/transactions")!;
    expect(txCall.url.searchParams.get("dataset_id")).toBe("SYN-D1");
    expect(txCall.url.searchParams.get("snapshot_id")).toBe("SYN-S1");
    expect(txCall.url.searchParams.get("limit")).toBe("100");
    // Single bounded page only: must not follow next_cursor.
    expect(calls.filter((c) => c.url.pathname === "/api/v1/transactions")).toHaveLength(1);

    routes["/api/v1/transactions"] = () => B.json(B.page([]));
    expect(await src.listTransactions({})).toEqual([]);

    routes["/api/v1/transactions"] = () => B.json(B.page([{ schema_version: "1.0.0", transaction_id: "BAD" }]));
    expect(await reason(src.listTransactions({}))).toContain("outside the v1 contract");
  });

  it("reports Transactions Unavailable when no dataset_id is available from /snapshots", async () => {
    routes["/api/v1/snapshots"] = () => B.json(B.page([]));
    expect(await reason(src.listTransactions({}))).toBe("no dataset_id available from /snapshots");
  });

  it("loads a valid report, maps 404 to undefined, and rejects invalid payloads", async () => {
    routes["/api/v1/cases/SYN-C1/report"] = () =>
      B.json({
        schema_version: "1.0.0",
        case_id: "SYN-C1",
        evidence_ids: ["SYN-E1", "SYN-E2"],
        summary: "Synthetic report summary.",
        generated_at: "2026-01-15T00:00:00Z",
        extra_field: "ignored",
      });
    expect(await src.getReport("SYN-C1")).toEqual({
      schema_version: "1.0.0",
      case_id: "SYN-C1",
      evidence_ids: ["SYN-E1", "SYN-E2"],
      summary: "Synthetic report summary.",
      generated_at: "2026-01-15T00:00:00Z",
    });

    expect(await src.getReport("SYN-MISSING")).toBeUndefined();

    routes["/api/v1/cases/SYN-BAD/report"] = () =>
      B.json({
        schema_version: "1.0.0",
        case_id: "SYN-BAD",
        evidence_ids: ["DUP", "DUP"],
        generated_at: "not-a-utc-time",
      });
    expect(await reason(src.getReport("SYN-BAD"))).toBe("the response missing summary; invalid evidence_ids, generated_at (outside the v1 contract, H-018)");
  });

  it("retries once, but not what cannot change", () => {
    expect(retryOnce(0, new Error("x"))).toBe(true);
    expect(retryOnce(1, new Error("x"))).toBe(false);
    expect(retryOnce(0, new Unavailable("x", "y"))).toBe(false);
    expect(retryOnce(0, new ApiProblem(401, "unauthorized", "m", null, null))).toBe(false);
    expect(retryOnce(0, new ApiProblem(502, null, null, null, null))).toBe(true);
    expect(retryOnce(0, new ApiProblem(null, null, null, null, null))).toBe(true);
  });
});

describe("the /snapshots answer", () => {
  it("is asked once for the snapshot list, the rings and the risk scores", async () => {
    routes["/api/v1/snapshots"] = () => B.json(B.page([B.snapshotRow("SYN-S1")]));
    routes["/api/v1/rings"] = () => B.json(B.page([B.ringRow("SYN-R1", "SYN-S1")]));
    routes["/api/v1/risk-scores"] = () => B.json(B.page([B.scorePresent("SYN-A1")]));
    // Unusable as snapshots (no schema_version, graph_id), usable for IDs and the dataset.
    await reason(src.listSnapshots());
    await reason(src.listSnapshots());
    await src.listCandidateRings();
    await src.listRiskScores(["SYN-A1"], "2026-01-01T10:00:00Z");
    await src.listRiskScores(["SYN-A1"], "2026-01-01T10:01:00Z");
    expect(snapshotCalls()).toBe(1);
    src.refresh!();
    await reason(src.listSnapshots());
    expect(snapshotCalls()).toBe(2);
  });

  it("keeps a failed answer until refresh, then asks again", async () => {
    let up = false;
    routes["/api/v1/snapshots"] = () => (up ? B.json(B.page([B.snapshotRow("SYN-S1")])) : B.json(B.apiError("internal", "boom"), 503));
    routes["/api/v1/rings"] = () => B.json(B.page([B.ringRow("SYN-R1", "SYN-S1")]));
    for (const ask of [() => src.listSnapshots(), () => src.listCandidateRings(), () => src.listRiskScores(["SYN-A1"]), () => src.listSnapshots()]) {
      expect(await ask().catch((e: unknown) => e)).toBeInstanceOf(ApiProblem);
    }
    expect(snapshotCalls()).toBe(1);
    up = true;
    expect(await src.listCandidateRings().catch((e: unknown) => e)).toBeInstanceOf(ApiProblem);
    expect(snapshotCalls()).toBe(1);
    src.refresh!();
    expect((await src.listCandidateRings()).map((r) => r.ring_id)).toEqual(["SYN-R1"]);
    expect(snapshotCalls()).toBe(2);
  });

  it("keeps an unusable answer, and a new source (mode switch) asks again", async () => {
    routes["/api/v1/snapshots"] = () => B.json(B.page([{ snapshot_id: "SYN-S1" }]));
    expect(await reason(src.listRiskScores(["SYN-A1"]))).toBe("1 of 1 rows have no snapshot_id or dataset_id");
    expect(await reason(src.listRiskScores(["SYN-A1"]))).toBe("1 of 1 rows have no snapshot_id or dataset_id");
    expect(snapshotCalls()).toBe(1);
    await reason(createHttpSource().listRiskScores(["SYN-A1"]));
    expect(snapshotCalls()).toBe(2);
  });
});

describe("case context in live mode", () => {
  it("preserves the case's explicit run when snapshot times are unavailable", async () => {
    const { QueryClient } = await import("@tanstack/react-query");
    const { setSource } = await import("@/api/client");
    const { mockSource } = await import("@/api/mockSource");
    const { resolveCaseContext } = await import("@/api/queries/caseContext");
    routes["/api/v1/cases/SYN-C1"] = () => B.json(B.caseRow("SYN-C1", "SYN-RUN1"));
    routes["/api/v1/snapshots"] = () => B.json(B.page([B.snapshotRow("SYN-S1")]));
    routes["/api/v1/rings"] = (url) => B.json(B.page([B.ringRow("SYN-R1", url.searchParams.get("snapshot_id")!)]));
    routes["/api/v1/evidence"] = () => B.json(B.page([B.evidenceRow("SYN-E1")]));
    routes["/api/v1/analysis/afce/SYN-RUN1"] = () => B.json(B.afceWrapper("SYN-RUN1"));
    setSource(src);
    try {
      const ctx = await resolveCaseContext(new QueryClient({ defaultOptions: { queries: { retry: false } } }), "SYN-C1");
      expect(ctx).toEqual({
        caseId: "SYN-C1",
        ringId: "SYN-R1",
        snapshotId: "SYN-S1",
        runId: "SYN-RUN1",
        runs: [],
        runsUnavailable:
          "the case's runs cannot be placed in time. Snapshots: the response missing schema_version, graph_id (outside the v1 contract, H-018)",
      });
      // Any other failure still fails the case.
      routes["/api/v1/evidence"] = () => B.json(B.apiError("internal", "boom"), 500);
      await expect(resolveCaseContext(new QueryClient({ defaultOptions: { queries: { retry: false } } }), "SYN-C1")).rejects.toBeInstanceOf(ApiProblem);
    } finally {
      setSource(mockSource);
    }
  });
});

describe("live run API client", () => {
  it("posts a run with body and idempotency_key and validates the 202 response", async () => {
    const { createRun } = await import("@/api/httpSource");
    let capturedBody: unknown = null;
    routes["/api/v1/runs"] = (_url, init) => {
      capturedBody = init?.body ? JSON.parse(String(init.body)) : null;
      expect(init?.method).toBe("POST");
      return B.json(
        {
          schema_version: "1.0.0",
          run_id: "run-1234567890abcdef",
          dataset_id: "sim-demo",
          snapshot_id: "snap-1234567890abcdef",
          case_id: "CASE-run-1234567890abcdef",
          currency: "USD",
          status: "queued",
          request_id: "req-abc123",
        },
        202,
      );
    };

    const res = await createRun({
      dataset_id: "sim-demo",
      currency: "USD",
      seed: 42,
      window: { days: 7 },
      idempotency_key: "idem-key-1",
    });

    expect(capturedBody).toEqual({
      dataset_id: "sim-demo",
      currency: "USD",
      seed: 42,
      window: { days: 7 },
      idempotency_key: "idem-key-1",
    });
    expect(res.run_id).toBe("run-1234567890abcdef");
    expect(res.status).toBe("queued");
    expect(res.case_id).toBe("CASE-run-1234567890abcdef");
  });

  it("retrieves and validates run status from GET /api/v1/runs/{run_id}", async () => {
    const { getRunStatus } = await import("@/api/httpSource");
    routes["/api/v1/runs/run-123"] = () =>
      B.json({
        schema_version: "1.0.0",
        run_id: "run-123",
        dataset_id: "sim-demo",
        snapshot_id: "snap-123",
        case_id: "CASE-run-123",
        currency: "USD",
        status: "running",
        created_at: "2026-12-26T00:00:00Z",
      });

    const res = await getRunStatus("run-123");
    expect(res.status).toBe("running");
    expect(res.case_id).toBe("CASE-run-123");
  });

  it("propagates HTTP errors as ApiProblem and rejects malformed responses as Unavailable", async () => {
    const { createRun, getRunStatus } = await import("@/api/httpSource");
    routes["/api/v1/runs"] = () => B.json(B.apiError("conflict", "duplicate key"), 409);
    await expect(createRun({ dataset_id: "sim-demo", idempotency_key: "k1" })).rejects.toBeInstanceOf(ApiProblem);

    routes["/api/v1/runs"] = () => B.json({ schema_version: "1.0.0", run_id: "r1" }, 202);
    await expect(createRun({ dataset_id: "sim-demo" })).rejects.toBeInstanceOf(Unavailable);

    routes["/api/v1/runs/missing"] = () => B.json(B.apiError("not_found", "Run not found"), 404);
    await expect(getRunStatus("missing")).rejects.toBeInstanceOf(ApiProblem);

    routes["/api/v1/runs/bad"] = () =>
      B.json({
        schema_version: "1.0.0",
        run_id: "bad",
        dataset_id: "sim-demo",
        snapshot_id: "snap-bad",
        case_id: null,
        currency: "USD",
        status: "bogus",
        created_at: "2026-12-26T00:00:00Z",
      });
    await expect(getRunStatus("bad")).rejects.toBeInstanceOf(Unavailable);
  });
});

describe("what main serves outside contracts/ (H-015, H-014, H-011, H-016, H-020)", () => {
  const snap = () => B.json(B.page([B.snapshotRow("SYN-S1")]));

  it("reads telemetry, and leaves out a latency the API did not measure", async () => {
    routes["/api/v1/telemetry"] = () => B.json(B.telemetryRow());
    expect(await src.getEngineTelemetry()).toEqual(B.telemetryRow());
    expect("latency_ms_p50" in (await src.getEngineTelemetry())).toBe(false);
    routes["/api/v1/telemetry"] = () => B.json({ ...B.telemetryRow(), events_sent: -1 });
    expect(await reason(src.getEngineTelemetry())).toMatch(/invalid events_sent/);
  });

  it("keeps the descriptors of a fingerprint and drops the other extra fields", async () => {
    routes["/api/v1/fingerprints"] = () => B.json(B.page([B.fingerprintRow("SYN-R1")]));
    const [f] = await src.listFingerprints();
    expect(f).toEqual({ schema_version: "1.0.0", ring_id: "SYN-R1", snapshot_id: "SYN-S1", descriptor_version: "genome-1", vector: [3, 0.33, 625, 1], descriptors: B.DESCRIPTORS });
  });

  it("never turns a value that is not a number into 0", async () => {
    routes["/api/v1/fingerprints"] = () => B.json(B.page([B.fingerprintRow("SYN-R1"), B.fingerprintRow("SYN-R2", [3, null, 625, 1])]));
    expect(await reason(src.listFingerprints())).toMatch(/^1 of 2 records invalid vector/);
    routes["/api/v1/fingerprints"] = () => B.json(B.page([B.fingerprintRow("SYN-R1", undefined, [{ name: "account_count" }])]));
    expect(await reason(src.listFingerprints())).toMatch(/invalid descriptors/);
  });

  it("reads coded reasons and the run context with the run", async () => {
    routes["/api/v1/analysis/afce/SYN-RUN1"] = () =>
      B.json({ ...B.afceWrapper("SYN-RUN1"), run_context: B.runContext, bystander_assessments: [B.bystanderRow("SYN-A1"), B.bystanderRow("SYN-A2", false)] });
    const [a, b] = await src.listBystanderAssessments("SYN-RUN1");
    expect(a).toEqual(B.bystanderRow("SYN-A1"));
    expect(b!.reasons).toBeUndefined();
    expect(await src.getAfceRunContext("SYN-RUN1")).toEqual(B.runContext);
    routes["/api/v1/analysis/afce/SYN-RUN1"] = () => B.json({ ...B.afceWrapper("SYN-RUN1"), bystander_assessments: [{ ...B.bystanderRow("SYN-A1"), reasons: ["plain text"] }] });
    expect(await reason(src.listBystanderAssessments("SYN-RUN1"))).toMatch(/invalid reasons/);
    expect(await src.getAfceRunContext("SYN-RUN1")).toBeUndefined();
  });

  it("asks for accounts with the snapshot's dataset, a page at a time", async () => {
    routes["/api/v1/snapshots"] = snap;
    routes["/api/v1/accounts"] = (url) => B.json(url.searchParams.get("cursor") ? B.page([B.accountRow("SYN-A2")]) : B.page([B.accountRow("SYN-A1")], "SYN-A1"));
    const first = await src.listAccounts("SYN-S1");
    expect(first).toEqual({ items: [B.accountRow("SYN-A1")], nextCursor: "SYN-A1" });
    expect((await src.listAccounts("SYN-S1", "SYN-A1")).nextCursor).toBeNull();
    const q = calls.at(-1)!.url.searchParams;
    expect([q.get("dataset_id"), q.get("snapshot_id"), q.get("cursor")]).toEqual(["SYN-D1", "SYN-S1", "SYN-A1"]);
    expect(await reason(src.listAccounts("NOPE"))).toMatch(/snapshot NOPE is not in the API's snapshot list/);
  });

  it("reads one account, tells null from missing, and answers undefined for an unknown one", async () => {
    routes["/api/v1/snapshots"] = snap;
    routes["/api/v1/accounts/SYN-A1"] = () => B.json(B.accountDetail("SYN-A1"));
    expect(await src.getAccount("SYN-A1", "SYN-S1")).toEqual(B.accountDetail("SYN-A1"));
    const none = { ...B.accountDetail("SYN-A1"), risk_score: null, account_role: null };
    routes["/api/v1/accounts/SYN-A1"] = () => B.json(none);
    expect(await src.getAccount("SYN-A1", "SYN-S1")).toEqual(none);
    const { risk_score: _dropped, ...without } = B.accountDetail("SYN-A1");
    routes["/api/v1/accounts/SYN-A1"] = () => B.json(without);
    expect(await reason(src.getAccount("SYN-A1", "SYN-S1"))).toMatch(/missing risk_score/);
    expect(await src.getAccount("SYN-A9", "SYN-S1")).toBeUndefined();
  });

  it("reads counterparties and refuses a malformed total", async () => {
    routes["/api/v1/snapshots"] = snap;
    const row = B.counterpartyRow("SYN-A1", "SYN-A2");
    routes["/api/v1/accounts/SYN-A1/counterparties"] = () => B.json(B.page([row]));
    expect((await src.listCounterparties("SYN-A1", "SYN-S1")).items).toEqual([row]);
    routes["/api/v1/accounts/SYN-A1/counterparties"] = () => B.json(B.page([{ ...row, incoming_amount_minor: 1.5 }]));
    expect(await reason(src.listCounterparties("SYN-A1", "SYN-S1"))).toMatch(/invalid incoming_amount_minor/);
  });
});
