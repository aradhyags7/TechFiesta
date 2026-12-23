/** Prism and Lab data layer: the synthetic records, the fixture lookups, and what is kept of an answer. */
import { QueryClient } from "@tanstack/react-query";
import { afterEach, describe, expect, it } from "vitest";
import afceSchema from "../../../../contracts/schemas/v1/engine/afce-result.schema.json";
import allocationSchema from "../../../../contracts/schemas/v1/engine/flow-allocation.schema.json";
import requestSchema from "../../../../contracts/schemas/v1/engine/counterfactual-request.schema.json";
import resultSchema from "../../../../contracts/schemas/v1/engine/counterfactual-result.schema.json";
import configurationSchema from "../../../../contracts/schemas/v1/simulation/configuration.schema.json";
import simulationResultSchema from "../../../../contracts/schemas/v1/simulation/simulation-result.schema.json";
import groundTruthSchema from "../../../../contracts/schemas/v1/simulation/ground-truth.schema.json";
import type { CounterfactualRequest, CounterfactualResult } from "@/api/generated/contracts";
import { findCounterfactual, mockSource } from "@/api/mockSource";
import { nextScenarioId, settleCounterfactual } from "@/api/mutations";
import { caseRuns } from "@/api/queries/caseContext";
import { qk } from "@/api/queryKeys";
import { currentBaseline, runAtCursor } from "@/hooks/useCaseAtCursor";
import * as fx from "@/mocks/fixtures/syntheticDemo";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";

const transfer = new Map(fx.transactions.map((t) => [t.transaction_id, t]));

function follows(record: object, schema: { required: string[]; properties: Record<string, unknown> }) {
  const keys = Object.keys(record);
  expect(keys.filter((k) => !(k in schema.properties)), "fields the contract does not allow").toEqual([]);
  expect(schema.required.filter((k) => !keys.includes(k)), "required fields missing").toEqual([]);
  expect((record as { schema_version: string }).schema_version).toBe("1.0.0");
}

const request = (excluded: string[], run_id = "R-001", scenario_id = "SYN-CF-T"): CounterfactualRequest => ({
  schema_version: "1.0.0",
  scenario_id,
  run_id,
  excluded_account_ids: excluded,
});

/** Every non-empty subset of `items`. */
const subsets = (items: string[]): string[][] =>
  items.reduce<string[][]>((all, item) => [...all, ...all.map((s) => [...s, item])], [[]]).filter((s) => s.length > 0);

afterEach(() => {
  useInvestigation.getState().reset();
  usePlayback.getState().reset();
});

describe("synthetic counterfactual records", () => {
  it("follow the contracts and are labelled synthetic", () => {
    for (const r of fx.counterfactualRuns) {
      follows(r, afceSchema);
      expect(r.run_id).toMatch(/^SYN-/);
      const listed = fx.counterfactualAllocations.filter((a) => a.run_id === r.run_id).map((a) => a.allocation_id);
      expect(listed.sort()).toEqual([...r.allocation_ids].sort());
    }
    for (const a of fx.counterfactualAllocations) {
      follows(a, allocationSchema);
      expect(a.allocation_id).toMatch(/^SYN-/);
      expect(Number.isSafeInteger(a.amount_minor) && a.amount_minor >= 0).toBe(true);
    }
    for (const f of fx.counterfactualResults) expect(f.simulated_run_id).toMatch(/^SYN-/);
  });

  it("give no allocation to a transfer of an excluded account, and never attribute more than was observed", () => {
    for (const f of fx.counterfactualResults) {
      for (const a of fx.counterfactualAllocations.filter((x) => x.run_id === f.simulated_run_id)) {
        const t = transfer.get(a.transaction_id)!;
        expect(f.excluded_account_ids).not.toContain(t.source_account_id);
        expect(f.excluded_account_ids).not.toContain(t.destination_account_id);
        expect(a.currency).toBe(t.currency);
        expect(a.amount_minor, a.allocation_id).toBeLessThanOrEqual(t.amount_minor);
      }
    }
  });

  it("never let an account pass on more attributed money than it received, unless it is the source", () => {
    for (const run of fx.counterfactualRuns) {
      const steps = fx.counterfactualAllocations
        .filter((a) => a.run_id === run.run_id)
        .map((a) => ({ a, t: transfer.get(a.transaction_id)! }))
        .sort((x, y) => Date.parse(x.t.timestamp) - Date.parse(y.t.timestamp));
      const receivers = new Set(steps.map((s) => s.t.destination_account_id));
      const held = new Map<string, number>();
      for (const { a, t } of steps) {
        if (receivers.has(t.source_account_id)) {
          const before = held.get(t.source_account_id) ?? 0;
          expect(a.amount_minor, `${run.run_id} ${a.allocation_id}`).toBeLessThanOrEqual(before);
          held.set(t.source_account_id, before - a.amount_minor);
        }
        held.set(t.destination_account_id, (held.get(t.destination_account_id) ?? 0) + a.amount_minor);
      }
    }
  });

  it("are not runs of any case, so no detection view finds them", () => {
    const runIds = new Set(fx.evidence.map((e) => e.run_id));
    for (const r of fx.counterfactualRuns) expect(runIds.has(r.run_id)).toBe(false);
    expect(caseRuns(fx.afceResults, fx.snapshots).map((r) => r.runId)).toEqual(["SYN-R-002", "R-001"]);
  });
});

describe("finding a counterfactual result", () => {
  it("matches the run and the set of excluded accounts, in any order", () => {
    const list: fx.CounterfactualFixture[] = [
      { run_id: "R-1", excluded_account_ids: ["C", "D"], simulated_run_id: "SYN-R-A", affected_account_ids: [] },
      { run_id: "R-1", excluded_account_ids: ["C"], simulated_run_id: "SYN-R-B", affected_account_ids: [] },
    ];
    expect(findCounterfactual(list, request(["D", "C"], "R-1"))?.simulated_run_id).toBe("SYN-R-A");
    expect(findCounterfactual(list, request(["C", "D"], "R-1"))?.simulated_run_id).toBe("SYN-R-A");
    expect(findCounterfactual(list, request(["C"], "R-1"))?.simulated_run_id).toBe("SYN-R-B");
    expect(findCounterfactual(list, request(["C", "D", "E"], "R-1"))).toBeUndefined();
    expect(findCounterfactual(list, request(["D"], "R-1"))).toBeUndefined();
    expect(findCounterfactual(list, request(["C", "D"], "R-2"))).toBeUndefined();
  });

  it("finds nothing at all for the 10:40 run SYN-R-002", () => {
    const active = [...new Set(fx.transactions.filter((t) => t.timestamp <= "2026-01-01T10:40:00Z").flatMap((t) => [t.source_account_id, t.destination_account_id]))];
    for (const s of subsets(active)) expect(findCounterfactual(fx.counterfactualResults, request(s, "SYN-R-002"))).toBeUndefined();
  });

  it("answers with the request's scenario ID and nothing the contract does not carry", async () => {
    const r = (await mockSource.submitCounterfactual(request(["M"], "R-001", "SYN-CF-7"))) as CounterfactualResult;
    follows(r, resultSchema);
    expect(r).toEqual({
      schema_version: "1.0.0",
      scenario_id: "SYN-CF-7",
      baseline_run_id: "R-001",
      simulated_run_id: "SYN-R-901",
      affected_account_ids: ["B", "M"],
    });
    follows(request(["M"]), requestSchema);
    expect(await mockSource.submitCounterfactual(request(["C", "D"]))).toBeUndefined();
    expect(await mockSource.submitCounterfactual(request(["M"], "SYN-R-002"))).toBeUndefined();
  });

  it("serves the simulated run's records by ID only", async () => {
    expect((await mockSource.getAfceResult("SYN-R-902"))?.allocation_ids).toHaveLength(5);
    expect((await mockSource.listFlowAllocations("SYN-R-902")).map((a) => a.allocation_id)).toContain("SYN-AL-917");
  });
});

describe("keeping an answer", () => {
  const req = request(["M"], "R-001", "SYN-CF-1");
  const result: CounterfactualResult = {
    schema_version: "1.0.0",
    scenario_id: "SYN-CF-1",
    baseline_run_id: "R-001",
    simulated_run_id: "SYN-R-901",
    affected_account_ids: ["B", "M"],
  };

  it("keeps it only while the same case and baseline run are open", () => {
    expect(settleCounterfactual(req, "CASE-001", result, { caseId: "CASE-001", runId: "R-001" })).toEqual({ kind: "result", result });
    expect(settleCounterfactual(req, "CASE-001", result, { caseId: "CASE-002", runId: "R-001" })).toEqual({
      kind: "ignored",
      reason: "the case changed to CASE-002",
    });
    expect(settleCounterfactual(req, "CASE-001", result, { caseId: "CASE-001", runId: "SYN-R-002" })).toEqual({
      kind: "ignored",
      reason: "the baseline run changed to SYN-R-002",
    });
    expect(settleCounterfactual(req, "CASE-001", result, { caseId: "CASE-001", runId: null })).toEqual({
      kind: "ignored",
      reason: "the replay left run R-001",
    });
  });

  it("says unavailable when there is no result, and ignores one for another scenario or baseline", () => {
    expect(settleCounterfactual(req, "CASE-001", null, { caseId: "CASE-001", runId: "R-001" })).toEqual({ kind: "unavailable" });
    expect(settleCounterfactual(req, "CASE-001", { ...result, scenario_id: "SYN-CF-9" }, { caseId: "CASE-001", runId: "R-001" }).kind).toBe("ignored");
    expect(settleCounterfactual(req, "CASE-001", { ...result, baseline_run_id: "SYN-R-002" }, { caseId: "CASE-001", runId: "R-001" }).kind).toBe("ignored");
  });

  it("reads the current baseline from the stores: the open run, or the newest run the replay reached", () => {
    const qc = new QueryClient();
    const runs = caseRuns(fx.afceResults, fx.snapshots);
    qc.setQueryData(qk.caseContext("CASE-001"), { caseId: "CASE-001", ringId: "SYN-C1", snapshotId: "S3", runId: "R-001", runs });
    useInvestigation.getState().openCase({ caseId: "CASE-001", ringId: "SYN-C1", runId: "R-001", snapshotId: "S3" });
    expect(currentBaseline(qc)).toEqual({ caseId: "CASE-001", runId: "R-001" });
    usePlayback.getState().seek("2026-01-01T10:40:00Z");
    expect(currentBaseline(qc)).toEqual({ caseId: "CASE-001", runId: "SYN-R-002" });
    usePlayback.getState().seek("2026-01-01T10:15:00Z");
    expect(currentBaseline(qc)).toEqual({ caseId: "CASE-001", runId: null });
    expect(runAtCursor({ replaying: true, asOf: null, openRun: "R-001", runs })).toBeNull();
  });

  it("gives every submission a new ID", async () => {
    const qc = new QueryClient();
    expect(nextScenarioId(qc)).toBe("SYN-CF-1");
    await qc.getMutationCache().build(qc, { mutationKey: qk.counterfactuals("CASE-001"), mutationFn: async () => null }).execute(undefined);
    await qc.getMutationCache().build(qc, { mutationKey: qk.counterfactuals("CASE-002"), mutationFn: async () => null }).execute(undefined);
    expect(nextScenarioId(qc)).toBe("SYN-CF-3");
  });

  it("clears the shown scenario when another case opens, not when the same one does", () => {
    const s = useInvestigation.getState();
    s.openCase({ caseId: "CASE-001", ringId: "SYN-C1" });
    s.setScenario("SYN-CF-1");
    useInvestigation.getState().openCase({ caseId: "CASE-001", ringId: "SYN-C1" });
    expect(useInvestigation.getState().scenarioId).toBe("SYN-CF-1");
    useInvestigation.getState().openCase({ caseId: "CASE-002", ringId: "SYN-C2" });
    expect(useInvestigation.getState().scenarioId).toBeNull();
  });
});

describe("synthetic simulation records", () => {
  it("follow the contracts, and the one result is the loaded scenario and dataset", async () => {
    for (const r of fx.simulationRuns) {
      follows(r.configuration, configurationSchema);
      follows(r.result, simulationResultSchema);
      expect(r.result.synthetic).toBe(true);
    }
    const r = await mockSource.submitSimulation({ schema_version: "1.0.0", scenario_id: "SCN-layered-01", seed: 7, event_count: 17 });
    expect(r).toEqual({ schema_version: "1.0.0", scenario_id: fx.scenario.scenario_id, dataset_id: fx.scenario.dataset_id, event_count: fx.transactions.length, synthetic: true });
    expect(await mockSource.submitSimulation({ schema_version: "1.0.0", scenario_id: "SCN-layered-01", seed: 8, event_count: 17 })).toBeUndefined();
    expect(await mockSource.submitSimulation({ schema_version: "1.0.0", scenario_id: "SCN-other", seed: 7, event_count: 17 })).toBeUndefined();
  });

  it("serve ground truth only for its own scenario", async () => {
    follows(fx.groundTruth, groundTruthSchema);
    expect((await mockSource.getGroundTruth("SCN-layered-01"))?.ring_ids).toEqual(["SYN-C1", "SYN-C2"]);
    expect(await mockSource.getGroundTruth("SCN-other")).toBeUndefined();
  });
});
