import { beforeEach, describe, expect, it } from "vitest";
import { useInvestigation } from "@/stores/investigation";

const store = () => useInvestigation.getState();

describe("investigation store", () => {
  beforeEach(() => store().reset());

  it("openCase sets the case context and selects the case", () => {
    store().openCase({ caseId: "CASE-001", ringId: "C1", runId: "R-001", snapshotId: "S3" });
    expect(store()).toMatchObject({
      caseId: "CASE-001",
      ringId: "C1",
      runId: "R-001",
      snapshotId: "S3",
      selection: { kind: "case", id: "CASE-001" },
    });
  });

  it("openCase never keeps the previous case's run or snapshot", () => {
    store().openCase({ caseId: "CASE-001", ringId: "C1", runId: "R-001", snapshotId: "S3" });
    store().openCase({ caseId: "CASE-002", ringId: "C2" });
    expect(store()).toMatchObject({ caseId: "CASE-002", ringId: "C2", runId: null, snapshotId: null });
  });

  it("openCase opens the inspector unless told to leave it alone", () => {
    store().setInspectorOpen(false);
    store().openCase({ caseId: "CASE-001", ringId: "C1", openInspector: false });
    expect(store().inspectorOpen).toBe(false);
    store().openCase({ caseId: "CASE-001", ringId: "C1" });
    expect(store().inspectorOpen).toBe(true);
  });

  it("clearing the selection leaves the inspector as it was", () => {
    store().select({ kind: "account", id: "B" });
    store().select({ kind: "none" });
    expect(store().inspectorOpen).toBe(true);
    store().setInspectorOpen(false);
    store().select({ kind: "none" });
    expect(store().inspectorOpen).toBe(false);
  });

  it("selecting what is already selected changes nothing, so nothing redraws", () => {
    store().select({ kind: "account", id: "M" });
    const before = store();
    store().select({ kind: "account", id: "M" });
    expect(store()).toBe(before);
    store().select({ kind: "transaction", id: "M" });
    expect(store().selection).toEqual({ kind: "transaction", id: "M" });
  });

  it("selecting the same item again still reopens a closed inspector", () => {
    store().select({ kind: "account", id: "M" });
    store().setInspectorOpen(false);
    store().select({ kind: "account", id: "M" });
    expect(store()).toMatchObject({ inspectorOpen: true, selection: { kind: "account", id: "M" } });
  });

  it("reset clears the case, selection, encoding and filters", () => {
    store().openCase({ caseId: "CASE-001", ringId: "C1", runId: "R-001", snapshotId: "S3" });
    store().select({ kind: "account", id: "B" });
    store().setScenario("SC-1");
    store().setMode("flow");
    store().setFilters({ minAmountMinor: 100 });
    store().reset();
    expect(store()).toMatchObject({
      caseId: null,
      ringId: null,
      snapshotId: null,
      runId: null,
      scenarioId: null,
      selection: { kind: "none" },
      mode: "risk",
      filters: { roles: null, minAmountMinor: null },
    });
  });
});
