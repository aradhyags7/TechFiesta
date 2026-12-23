import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fixtureSource, getSource, setSource } from "@/api/client";
import { switchSource } from "@/api/switchSource";
import type { DataSource } from "@/api/source";

// The live source, answering as the backend does for a case with one ring and no evidence.
vi.mock("@/api/httpSource", async () => {
  const { fixtureSource } = await vi.importActual<typeof import("@/api/client")>("@/api/client");
  const live: DataSource = {
    ...fixtureSource,
    mode: "live",
    getCase: async (id: string) =>
      id === "SYN-CASE-1" ? { schema_version: "1.0.0", case_id: id, ring_ids: ["SYN-RING-1"], evidence_ids: [], status: "open" } : null,
    listCandidateRings: async () => [],
    listSnapshots: async () => [],
    listEvidence: async () => [],
  } as DataSource;
  return { createHttpSource: () => live };
});
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";

describe("switchSource", () => {
  const originalUrl = window.location.href;

  beforeEach(() => {
    window.history.replaceState({}, "", "/");
    setSource(fixtureSource);
    useInvestigation.getState().reset();
    usePlayback.getState().reset();
  });

  afterEach(() => {
    window.history.replaceState({}, "", originalUrl);
    setSource(fixtureSource);
    useInvestigation.getState().reset();
    usePlayback.getState().reset();
  });

  it("preserves case_id from the URL when switching Fixture -> Live API while clearing stale context", () => {
    const qc = new QueryClient();
    qc.setQueryData(["report", "CASE-001"], { summary: "fixture" });
    useInvestigation.getState().openCase({
      caseId: "CASE-001",
      ringId: "RING-1",
      runId: "RUN-1",
      snapshotId: "SNAP-1",
    });
    window.history.replaceState({}, "", "/reports?case_id=SYN-CASE-1");

    switchSource("live", qc);

    expect(getSource().mode).toBe("live");
    expect(qc.getQueryData(["report", "CASE-001"])).toBeUndefined();
    const state = useInvestigation.getState();
    expect(state.caseId).toBe("SYN-CASE-1");
    expect(state.ringId).toBeNull();
    expect(state.runId).toBeNull();
    expect(state.snapshotId).toBeNull();
    expect(state.scenarioId).toBeNull();
  });

  it("then opens that case's ring from the live records, so ring views do not say no case is open", async () => {
    const qc = new QueryClient();
    window.history.replaceState({}, "", "/explorer?case_id=SYN-CASE-1");

    switchSource("live", qc);

    await vi.waitFor(() => expect(useInvestigation.getState().ringId).toBe("SYN-RING-1"));
    expect(useInvestigation.getState().caseId).toBe("SYN-CASE-1");
  });

  it("leaves a case the API does not have open with no ring", async () => {
    const qc = new QueryClient();
    window.history.replaceState({}, "", "/explorer?case_id=CASE-MISSING");

    switchSource("live", qc);
    await new Promise((r) => setTimeout(r, 20));

    expect(useInvestigation.getState()).toMatchObject({ caseId: "CASE-MISSING", ringId: null });
  });

  it("clears caseId when no case_id query param is present", () => {
    const qc = new QueryClient();
    useInvestigation.getState().openCase({ caseId: "CASE-001", ringId: "RING-1" });

    switchSource("live", qc);

    expect(getSource().mode).toBe("live");
    expect(useInvestigation.getState().caseId).toBeNull();
  });

  it("clears caseId when switching back Live API -> Fixture", () => {
    const qc = new QueryClient();
    window.history.replaceState({}, "", "/reports?case_id=SYN-CASE-1");
    switchSource("live", qc);
    expect(useInvestigation.getState().caseId).toBe("SYN-CASE-1");

    switchSource("fixture", qc);

    expect(getSource().mode).toBe("fixture");
    expect(useInvestigation.getState().caseId).toBeNull();
  });
});
