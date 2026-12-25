/** Renders the real shell and routes, so these cover actual route changes. */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getSource, setSource } from "@/api/client";
import { mockSource } from "@/api/mockSource";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";

// jsdom has no ResizeObserver; the virtual table and tooltips expect one.
vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
// jsdom reports a 1024px window. These tests cover the docked layout; Playwright covers the drawers.
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

const store = () => useInvestigation.getState();

function open(url: string) {
  const router = createMemoryRouter(routes, { initialEntries: [url] });
  render(<Providers><RouterProvider router={router} /></Providers>);
  const at = () => router.state.location.pathname + router.state.location.search;
  return { router, at };
}

beforeEach(() => {
  store().reset();
  usePlayback.getState().reset();
});
afterEach(() => {
  cleanup();
  setSource(mockSource);
});

describe("the bare address", () => {
  it("is the homepage, outside the workstation", async () => {
    const { at } = open("/");
    expect(await screen.findByRole("link", { name: "Open workstation" }, { timeout: 10_000 })).toBeTruthy();
    expect(screen.queryByRole("navigation", { name: "Workstation views" })).toBeNull();
    expect(at()).toBe("/");
  });

  it("is where the old /welcome address goes", async () => {
    const { at } = open("/welcome");
    await waitFor(() => expect(at()).toBe("/"));
  });

  it("sends a link from before the Command Center had its own path there, with its case", async () => {
    const { at } = open("/?case_id=CASE-001");
    await waitFor(() => expect(store().caseId).toBe("CASE-001"));
    expect(at()).toBe("/command-center?case_id=CASE-001");
  });

  it("is not where the Command Center link or the g c shortcut go", async () => {
    const { at } = open("/explorer");
    expect((await screen.findByRole("link", { name: "Command Center" })).getAttribute("href")).toBe("/command-center");
    fireEvent.keyDown(document.body, { key: "g" });
    fireEvent.keyDown(document.body, { key: "c" });
    await waitFor(() => expect(at()).toBe("/command-center"));
  });
});

describe("case deep links", () => {
  it("restores the case, ring, snapshot and run from the URL", async () => {
    const { at } = open("/explorer?case_id=CASE-001");
    await waitFor(() => expect(store().caseId).toBe("CASE-001"));
    expect(store()).toMatchObject({ ringId: "SYN-C1", snapshotId: "S3", runId: "R-001" });
    expect(at()).toBe("/explorer?case_id=CASE-001");
  });

  it("reports an unknown case and opens nothing", async () => {
    const { at } = open("/explorer?case_id=CASE-404");
    expect((await screen.findByRole("alert")).textContent).toContain("Case not found: CASE-404");
    expect(store().caseId).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(at()).toBe("/explorer");
  });

  it("leaves the run empty when two of the case's runs analysed the same snapshot", async () => {
    // The evidence names R-001 (11:00) and SYN-R-002 (10:40). Put both on 11:00, and neither is the newest.
    setSource({
      ...getSource(),
      getAfceResult: async (runId) => {
        const result = await mockSource.getAfceResult(runId);
        return result && { ...result, snapshot_id: "S3" };
      },
    });
    open("/explorer?case_id=CASE-001");
    await waitFor(() => expect(store().caseId).toBe("CASE-001"));
    expect(store().runId).toBeNull();
  });

  it("follows back and forward between cases", async () => {
    const { router } = open("/explorer?case_id=CASE-001");
    await waitFor(() => expect(store().caseId).toBe("CASE-001"));
    await act(() => router.navigate("/explorer?case_id=CASE-002"));
    await waitFor(() => expect(store().caseId).toBe("CASE-002"));
    expect(store().ringId).toBe("SYN-C2");
    await act(() => router.navigate(-1));
    await waitFor(() => expect(store().caseId).toBe("CASE-001"));
  });

  it("drops the parameter when the investigation is reset", async () => {
    const { at } = open("/explorer?case_id=CASE-001");
    await waitFor(() => expect(store().caseId).toBe("CASE-001"));
    act(() => store().reset());
    await waitFor(() => expect(at()).toBe("/explorer"));
    expect(store().caseId).toBeNull();
  });
});

describe("shared state across routes", () => {
  it("keeps the case and selection when the view changes", async () => {
    const { at } = open("/explorer?case_id=CASE-001");
    await waitFor(() => expect(store().caseId).toBe("CASE-001"));
    act(() => store().select({ kind: "account", id: "B" }));

    fireEvent.click(screen.getByRole("link", { name: "AFCE Reconstruction" }));
    await waitFor(() => expect(at()).toBe("/afce?case_id=CASE-001"));
    expect(store()).toMatchObject({ caseId: "CASE-001", runId: "R-001", selection: { kind: "account", id: "B" } });
  });

  it("puts the case back in the URL when a link leaves it out", async () => {
    const { router, at } = open("/explorer?case_id=CASE-001");
    await waitFor(() => expect(store().caseId).toBe("CASE-001"));
    await act(() => router.navigate("/chronos"));
    await waitFor(() => expect(at()).toBe("/chronos?case_id=CASE-001"));
  });
});

describe("shortcuts in the shell", () => {
  const press = (key: string) => fireEvent.keyDown(document.body, { key });

  it("navigates, toggles the inspector and plays or pauses", async () => {
    const { at } = open("/command-center");
    press("g");
    press("e");
    await waitFor(() => expect(at()).toBe("/explorer"));
    press("i");
    expect(store().inspectorOpen).toBe(false);
    press(" ");
    expect(usePlayback.getState().status).toBe("playing");
    press(" ");
    expect(usePlayback.getState().status).toBe("paused");
  });

  it("keeps a case that is still loading when the view changes", async () => {
    const { at } = open("/command-center?case_id=CASE-001");
    press("g");
    press("e");
    await waitFor(() => expect(at()).toBe("/explorer?case_id=CASE-001"));
    await waitFor(() => expect(store().caseId).toBe("CASE-001"));
    expect(at()).toBe("/explorer?case_id=CASE-001");
  });

  it("does not restart a replay that has ended", () => {
    open("/command-center");
    act(() => usePlayback.getState().setStatus("ended"));
    press(" ");
    expect(usePlayback.getState().status).toBe("ended");
  });

  it("opens the help dialog, which then blocks the other shortcuts", async () => {
    open("/command-center");
    press("?");
    expect(await screen.findByRole("dialog", { name: "Keyboard shortcuts" })).toBeTruthy();
    press("i");
    expect(store().inspectorOpen).toBe(true);
  });
});
