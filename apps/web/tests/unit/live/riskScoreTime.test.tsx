/** Live risk scores are asked for as of the replay time; "now" only with no replay loaded. */
import { act, cleanup, render, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setSource } from "@/api/client";
import { createHttpSource } from "@/api/httpSource";
import { mockSource } from "@/api/mockSource";
import { useRiskScores } from "@/api/queries";
import { scoreTime } from "@/hooks/useRiskScoreTime";
import { usePlayback } from "@/stores/playback";
import * as B from "./backendShapes";

const T1 = "2026-01-01T10:00:00Z";
const T2 = "2026-01-01T10:05:00Z";

describe("scoreTime", () => {
  it("live: the replay time while a replay is loaded, now only when none is", () => {
    expect(scoreTime("live", { status: "idle", asOf: null })).toEqual({ ask: true, asOf: undefined });
    for (const status of ["playing", "paused", "reconnecting", "stale", "ended", "error"] as const) {
      expect(scoreTime("live", { status, asOf: T1 })).toEqual({ ask: true, asOf: T1 });
    }
  });

  it("live: a started replay with no time yet asks for nothing, so no later score arrives", () => {
    expect(scoreTime("live", { status: "playing", asOf: null })).toEqual({ ask: false });
    expect(scoreTime("live", { status: "reconnecting", asOf: null })).toEqual({ ask: false });
  });

  it("fixture: no time; the views keep the scores at or before the cursor", () => {
    expect(scoreTime("fixture", { status: "paused", asOf: T1 })).toEqual({ ask: true, asOf: undefined });
    expect(scoreTime("fixture", { status: "idle", asOf: null })).toEqual({ ask: true, asOf: undefined });
  });
});

describe("live risk-score requests", () => {
  let asked: string[];
  beforeEach(() => {
    asked = [];
    usePlayback.getState().reset();
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string) => {
        const url = new URL(input, "http://localhost");
        if (url.pathname === "/api/v1/snapshots") return B.json(B.page([B.snapshotRow("SYN-S1")]));
        if (url.pathname === "/api/v1/risk-scores") {
          asked.push(url.searchParams.get("as_of")!);
          return B.json(B.page([B.scorePresent("SYN-A1")]));
        }
        return B.json(B.apiError("not_found", `Route '${url.pathname}' not found`), 404);
      }),
    );
    setSource(createHttpSource());
  });
  afterEach(() => {
    cleanup();
    setSource(mockSource);
    usePlayback.getState().reset();
    vi.unstubAllGlobals();
  });

  function Probe() {
    useRiskScores(["SYN-A1"]);
    return null;
  }
  const mount = () =>
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <Probe />
      </QueryClientProvider>,
    );

  it("sends the replay time exactly as the event gave it", async () => {
    const src = createHttpSource();
    await src.listRiskScores(["SYN-A1"], T1);
    expect(asked).toEqual([T1]);
  });

  it("asks as of now with no replay loaded, and as of the replay time once one is paused", async () => {
    const before = new Date(Date.now() - 1000).toISOString();
    mount();
    await waitFor(() => expect(asked).toHaveLength(1));
    expect(asked[0]! >= before.replace(/\.\d{3}Z$/, "Z")).toBe(true);

    act(() => {
      const gen = usePlayback.getState().seek(null);
      usePlayback.getState().note(gen, "SYN-E1", T1);
    });
    await waitFor(() => expect(asked).toContain(T1));
    expect(usePlayback.getState().status).toBe("paused");
    expect(asked.at(-1)).toBe(T1);
  });

  it("asks for nothing while a restarted stream has no replay time yet", async () => {
    act(() => void usePlayback.getState().restartStream());
    mount();
    await new Promise((r) => setTimeout(r, 200));
    expect(asked).toEqual([]);
  });

  it("follows a burst of events at most once a second, and the last time lands", async () => {
    act(() => {
      const gen = usePlayback.getState().restartStream();
      usePlayback.getState().note(gen, "SYN-E0", T1);
    });
    mount();
    await waitFor(() => expect(asked).toEqual([T1]));
    // One event every 50 ms for 1.5 s, each rendered: 30 replay times.
    const gen = usePlayback.getState().generation;
    for (let i = 1; i <= 30; i++) {
      await act(async () => {
        usePlayback.getState().note(gen, `SYN-E${i}`, `2026-01-01T10:${String(i).padStart(2, "0")}:00Z`);
        await new Promise((r) => setTimeout(r, 50));
      });
    }
    await waitFor(() => expect(asked.at(-1)).toBe("2026-01-01T10:30:00Z"), { timeout: 3000 });
    expect(asked[0]).toBe(T1);
    expect(asked.length).toBeLessThanOrEqual(4);
    expect(asked).toEqual([...asked].sort());
  });

  it("goes back to now when the replay is reset", async () => {
    act(() => {
      const gen = usePlayback.getState().seek(null);
      usePlayback.getState().note(gen, "SYN-E1", T2);
    });
    mount();
    await waitFor(() => expect(asked).toEqual([T2]));
    act(() => void usePlayback.getState().reset());
    await waitFor(() => expect(asked).toHaveLength(2));
    expect(asked[1]! > T2).toBe(true);
  });
});
