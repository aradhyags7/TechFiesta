import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fixtureSource, getSource, setSource } from "@/api/client";
import { switchSource } from "@/api/switchSource";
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
