/** Live mode in the shell, on mocked routes shaped as the backend answers. */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fixtureSource, getSource, setSource } from "@/api/client";
import { ApiProblem, Unavailable } from "@/api/http";
import { mockSource } from "@/api/mockSource";
import { switchSource } from "@/api/switchSource";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { ErrorState, StreamNotice } from "@/components/feedback/Provenance";
import { FeedbackForm } from "@/features/investigations/FeedbackForm";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import * as B from "./backendShapes";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => {
  useInvestigation.getState().reset();
  usePlayback.getState().reset();
  setSource(mockSource);
  fetchMock = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(input, "http://localhost");
    if (url.pathname === "/api/v1/cases") return B.json(B.page([B.caseRow("SYN-C1", "SYN-RUN1")]));
    if (url.pathname === "/api/v1/cases/SYN-C1/feedback" && init?.method === "POST") return B.json(B.auditEvent("SYN-C1"), 201);
    return B.json(B.apiError("not_found", `Route '${url.pathname}' not found`), 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  cleanup();
  setSource(mockSource);
  vi.unstubAllGlobals();
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
});

describe("source switch", () => {
  it("drops every cached answer, the open case and the replay generation", async () => {
    const qc = new QueryClient();
    qc.setQueryData(["cases"], [{ case_id: "CASE-001" }]);
    useInvestigation.getState().openCase({ caseId: "CASE-001", ringId: "R1" });
    usePlayback.getState().play();
    const gen = usePlayback.getState().generation;
    switchSource("live", qc);
    expect(getSource().mode).toBe("live");
    expect(qc.getQueryData(["cases"])).toBeUndefined();
    expect(useInvestigation.getState().caseId).toBeNull();
    expect(usePlayback.getState()).toMatchObject({ generation: gen + 1, status: "idle" });
    switchSource("fixture", qc);
    expect(getSource()).toBe(fixtureSource);
  });

  it("is in the top bar, starts on Fixture, and shows live answers without fixture data", async () => {
    // Snapshots and transactions as the backend now answers them (GET /api/v1/transactions is served).
    const base = fetchMock.getMockImplementation() as (input: string, init?: RequestInit) => Promise<Response>;
    fetchMock.mockImplementation(async (input: string, init?: RequestInit) => {
      const url = new URL(input, "http://localhost");
      if (url.pathname === "/api/v1/snapshots") return B.json(B.page([B.snapshotRow("SYN-S1")]));
      if (url.pathname === "/api/v1/transactions") return B.json(B.page([B.txPayload("SYN-TX-1", "2026-01-01T09:00:00Z")]));
      return base(input, init);
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/command-center"] });
    render(<Providers><RouterProvider router={router} /></Providers>);
    const group = await screen.findByRole("group", { name: "Data source" }, { timeout: 10_000 });
    expect(within(group).getByRole("radio", { name: "Fixture" })).toHaveProperty("checked", true);
    expect(await screen.findByText("Synthetic fixture")).toBeTruthy();

    fireEvent.click(within(group).getByRole("radio", { name: "Live API" }));
    await waitFor(() => expect(getSource().mode).toBe("live"));
    expect(within(group).getByRole("radio", { name: "Live API" })).toHaveProperty("checked", true);
    expect(screen.queryByText("Synthetic fixture")).toBeNull();
    // Live answers: the live case, and transactions asked of the live dataset. No fixture rows.
    // Lazy views load slowly while the whole suite runs in parallel.
    expect((await screen.findAllByText("SYN-C1", {}, { timeout: 10_000 })).length).toBeGreaterThan(0);
    await waitFor(
      () => expect(fetchMock.mock.calls.some(([u]) => /^\/api\/v1\/transactions\?/.test(String(u)) && String(u).includes("dataset_id=SYN-D1"))).toBe(true),
      { timeout: 10_000 },
    );
    expect(screen.queryByText("CASE-001")).toBeNull();
    expect(fetchMock).toHaveBeenCalled();
    for (const [u] of fetchMock.mock.calls) expect(String(u)).toMatch(/^\/api\/v1\//);
    // No query key built from fixture records reaches the live API.
    for (const [u] of fetchMock.mock.calls) expect(String(u)).not.toMatch(/CASE-00|account_ids=(X1|A)\b/);
  });
});

describe("error and stream states", () => {
  it("shows Unavailable with its reason and no retry; an API error keeps the retry", () => {
    const { rerender } = render(<ErrorState what="snapshots" onRetry={() => {}} error={new Unavailable("Snapshots", "the response missing graph_id")} />);
    expect(screen.getByText("Unavailable")).toBeTruthy();
    expect(screen.getByText("Snapshots: the response missing graph_id")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    rerender(<ErrorState what="cases" onRetry={() => {}} error={new ApiProblem(401, "unauthorized", "Missing x-test-reviewer-id header", null, "missing request_id")} />);
    expect(screen.getByText("Couldn't load cases")).toBeTruthy();
    expect(screen.getByText("HTTP 401 · unauthorized · Missing x-test-reviewer-id header (error body missing request_id)")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("Try again asks the source to forget the answers it keeps, then retries", () => {
    const refresh = vi.fn();
    const onRetry = vi.fn();
    setSource({ ...mockSource, mode: "live", label: "Live API", refresh });
    render(<ErrorState what="snapshots" onRetry={onRetry} error={new ApiProblem(503, "internal", "boom", "req-1", null)} />);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("reports a stale stream, and a stopped one with the server's error", async () => {
    setSource({ ...mockSource, mode: "live", label: "Live API" });
    render(<StreamNotice />);
    act(() => usePlayback.getState().setStatus("stale"));
    expect(screen.getByText(/Event stream stale/)).toBeTruthy();
    act(() => usePlayback.getState().failStream(usePlayback.getState().generation, { status: 401, code: "unauthorized", message: "HTTP 401 · unauthorized" }));
    expect(screen.getByText("Event stream disconnected.")).toBeTruthy();
    expect(screen.getByText("HTTP 401 · unauthorized")).toBeTruthy();
  });
});

describe("snapshots in live mode", () => {
  it("asks /snapshots once across views after a failed answer, and again after a mode switch", async () => {
    const snapshots = () => fetchMock.mock.calls.filter(([u]) => new URL(String(u), "http://localhost").pathname === "/api/v1/snapshots").length;
    const router = createMemoryRouter(routes, { initialEntries: ["/command-center"] });
    render(<Providers><RouterProvider router={router} /></Providers>);
    const group = await screen.findByRole("group", { name: "Data source" }, { timeout: 10_000 });
    fireEvent.click(within(group).getByRole("radio", { name: "Live API" }));
    // The mocked API answers /snapshots with a 404 (an API error, not retried).
    await waitFor(() => expect(snapshots()).toBe(1), { timeout: 10_000 });
    for (const path of ["/explorer", "/chronos", "/live", "/command-center"]) {
      await act(async () => {
        await router.navigate(path);
        await new Promise((r) => setTimeout(r, 600));
      });
    }
    expect(snapshots()).toBe(1);
    fireEvent.click(within(group).getByRole("radio", { name: "Fixture" }));
    fireEvent.click(within(group).getByRole("radio", { name: "Live API" }));
    await waitFor(() => expect(snapshots()).toBe(2), { timeout: 10_000 });
  }, 30_000);
});

describe("feedback in live mode", () => {
  it("asks for no reviewer ID and shows the reviewer the server recorded", async () => {
    switchSource("live", new QueryClient());
    render(
      <QueryClientProvider client={new QueryClient()}>
        <FeedbackForm caseId="SYN-C1" reviewerId="" onReviewerId={() => {}} />
      </QueryClientProvider>,
    );
    expect(screen.queryByLabelText("Reviewer ID")).toBeNull();
    expect(screen.getByText("Reviewer: set by the API from your sign-in")).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "Approve" }));
    fireEvent.click(screen.getByRole("button", { name: "Record decision" }));
    expect(await screen.findByText("SYN-REVIEWER")).toBeTruthy();
    expect(screen.queryByText(/Synthetic: nothing was saved/)).toBeNull();
    const post = fetchMock.mock.calls.find(([, init]) => (init as RequestInit | undefined)?.method === "POST")!;
    expect(JSON.parse((post[1] as RequestInit).body as string)).toEqual({ decision: "approve" });
  });
});
