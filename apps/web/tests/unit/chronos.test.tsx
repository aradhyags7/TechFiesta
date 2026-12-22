/** Chronos: the timeline's rules about time, and the view through the real routes. */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { emergences, snapshots, timelines, transactions } from "@/mocks/fixtures/syntheticDemo";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import { toEnvelope } from "@/visualization/simulation/fixtureReplay";
import { shownSnapshot, timelineModel, type TimelineInput } from "@/visualization/timeline/timelineModel";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

const at = (hhmm: string) => `2026-01-01T${hhmm}:00Z`;
const snap = (id: string) => snapshots.find((s) => s.snapshot_id === id)!;
const sorted = [snap("S1"), snap("S2"), snap("S3")];
const base: TimelineInput = {
  snapshots,
  transactions,
  emergence: emergences.find((e) => e.ring_id === "SYN-C1")!,
  ringTimeline: timelines.find((t) => t.ring_id === "SYN-C1")!,
  cursor: null,
  replaying: false,
};

describe("timelineModel", () => {
  it("shows everything loaded when no replay runs", () => {
    const m = timelineModel(base);
    expect(m.transfers).toHaveLength(transactions.length);
    expect(m.snapshots.map((s) => [s.id, s.reached, s.inRing])).toEqual([["S1", true, true], ["S2", true, true], ["S3", true, true]]);
    expect(m.emergence).toMatchObject({ state: "shown", estimatedAt: at("10:00"), detectedAt: at("10:40"), lagMinutes: 40 });
    expect(m.cursorT).toBeNull();
  });

  it("draws no transfer after the cursor", () => {
    const m = timelineModel({ ...base, replaying: true, cursor: at("10:15") });
    expect(m.transfers.every((t) => t.t <= Date.parse(at("10:15")))).toBe(true);
    expect(m.transfers.map((t) => t.id)).toContain("TX-0006");
    expect(m.transfers.map((t) => t.id)).not.toContain("TX-0007");
    expect(m.snapshots.map((s) => s.reached)).toEqual([true, false, false]);
  });

  it("hides both emergence marks until the ring is detected", () => {
    expect(timelineModel({ ...base, replaying: true, cursor: at("10:39") }).emergence).toEqual({ state: "later" });
    expect(timelineModel({ ...base, replaying: true, cursor: null }).emergence).toEqual({ state: "later" });
    expect(timelineModel({ ...base, replaying: true, cursor: at("10:40") }).emergence.state).toBe("shown");
  });

  it("reaches nothing in a replay that has delivered nothing", () => {
    const m = timelineModel({ ...base, replaying: true, cursor: null });
    expect(m.transfers).toEqual([]);
    expect(m.snapshots.every((s) => !s.reached)).toBe(true);
  });

  it("tells a missing record from one still loading", () => {
    expect(timelineModel({ ...base, emergence: null }).emergence).toEqual({ state: "none" });
    expect(timelineModel({ ...base, emergence: undefined }).emergence).toEqual({ state: "loading" });
    expect(timelineModel({ ...base, ringTimeline: null }).snapshots.every((s) => s.inRing === null)).toBe(true);
    const c2 = timelineModel({ ...base, ringTimeline: timelines.find((t) => t.ring_id === "SYN-C2")! });
    expect(c2.snapshots.map((s) => s.inRing)).toEqual([false, true, true]);
  });
});

describe("shownSnapshot", () => {
  it("is the newest snapshot reached, or without a replay the open one", () => {
    expect(shownSnapshot(sorted, { replaying: true, cursor: at("10:44"), openSnapshotId: null })?.snapshot_id).toBe("S2");
    expect(shownSnapshot(sorted, { replaying: true, cursor: at("10:10"), openSnapshotId: "S3" })).toBeNull();
    expect(shownSnapshot(sorted, { replaying: true, cursor: null, openSnapshotId: "S3" })).toBeNull();
    expect(shownSnapshot(sorted, { replaying: false, cursor: null, openSnapshotId: "S2" })?.snapshot_id).toBe("S2");
    expect(shownSnapshot(sorted, { replaying: false, cursor: null, openSnapshotId: null })?.snapshot_id).toBe("S3");
  });
});

describe("Chronos view", () => {
  const graph = () => screen.getByRole("img", { name: /^Ring SYN-C1 at snapshot/ });
  const mark = (id: string) => screen.getByRole("button", { name: new RegExp(`^Seek to snapshot ${id},`) });
  const timeline = () => screen.getByTestId("chronos-timeline");
  const drawnTransfers = () => [...timeline().querySelectorAll("[data-transfer]")].map((el) => el.getAttribute("data-transfer"));

  async function open() {
    const router = createMemoryRouter(routes, { initialEntries: ["/chronos?case_id=CASE-001"] });
    render(<Providers><RouterProvider router={router} /></Providers>);
    await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-001"));
    await screen.findByTestId("chronos-timeline");
  }
  async function seekTo(id: string) {
    fireEvent.click(mark(id));
    await waitFor(() => expect(graph().getAttribute("aria-label")).toMatch(new RegExp(`at snapshot ${id}:`)));
  }

  beforeEach(() => {
    useInvestigation.getState().reset();
    usePlayback.getState().reset();
  });
  afterEach(cleanup);

  it("hides later edges after seeking backwards", async () => {
    await open();
    await seekTo("S3");
    expect(within(graph()).getByLabelText("Account F")).toBeTruthy();
    expect(within(graph()).getByText(/^TX-0015:/)).toBeTruthy();

    await seekTo("S2");
    expect(within(graph()).queryByLabelText("Account F")).toBeNull(); // F's first transfer is at 10:52
    expect(within(graph()).queryByText(/^TX-0015:/)).toBeNull();
    expect(within(graph()).queryByText(/^TX-0014:/)).toBeNull(); // 10:44
    expect(drawnTransfers()).not.toContain("TX-0014");
    expect(drawnTransfers()).toContain("TX-0013"); // 10:38
  });

  it("ignores events of the generation before a seek", async () => {
    await open();
    await seekTo("S3");
    const old = usePlayback.getState().generation;
    await seekTo("S2");
    const late = transactions.find((t) => t.transaction_id === "TX-0015")!;
    act(() => {
      expect(usePlayback.getState().apply(old, toEnvelope(late))).toBe(false);
    });
    expect(usePlayback.getState().asOf).toBe(snap("S2").as_of);
    expect(drawnTransfers()).not.toContain("TX-0015");
    expect(within(graph()).queryByText(/^TX-0015:/)).toBeNull();
  });

  it("draws estimated emergence and detection as two marks, only once detected", async () => {
    await open();
    expect(await screen.findByRole("img", { name: /^Estimated emergence 10:00:00 UTC/ })).toBeTruthy();
    expect(screen.getByRole("img", { name: /^Detected 10:40:00 UTC/ })).toBeTruthy();

    fireEvent.click(mark("S1"));
    await waitFor(() => expect(screen.getByTestId("emergence-note").textContent).toBe("Emergence: not yet detected at 10:15:00 UTC"));
    expect(screen.queryByTestId("emergence-marks")).toBeNull();
    expect(await screen.findByText("Ring SYN-C1 has no record at snapshot S1")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Step forward to S2" }));
    await waitFor(() => expect(screen.getByTestId("emergence-marks")).toBeTruthy());
  });

  it("drives the playback store from its controls", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Step back to S3" }));
    await waitFor(() => expect(usePlayback.getState()).toMatchObject({ asOf: snap("S3").as_of, status: "paused" }));
    expect(screen.getByRole("button", { name: "Step forward" }).hasAttribute("disabled")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Step back to S2" }));
    await waitFor(() => expect(usePlayback.getState().asOf).toBe(snap("S2").as_of));
    fireEvent.click(screen.getByRole("button", { name: "Play replay" }));
    expect(usePlayback.getState().status).toBe("playing");
    fireEvent.click(screen.getByRole("button", { name: "Pause replay" }));
    expect(usePlayback.getState().status).toBe("paused");
  });
});
