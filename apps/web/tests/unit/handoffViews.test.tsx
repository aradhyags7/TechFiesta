/**
 * The views wired to what main serves at 48fddd0: Accounts, engine telemetry, run
 * context, coded Aegis reasons, Genome feature names; and the Chronos label layout.
 * Records are the backend's shapes (live/backendShapes.ts), in a test-only source.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { BackendAccountDetail, BackendBystanderAssessment, BackendCounterparty, BackendFingerprint, BackendTelemetry } from "@/api/backendContracts";
import { setSource } from "@/api/client";
import { Unavailable } from "@/api/http";
import { mockSource } from "@/api/mockSource";
import type { DataSource } from "@/api/source";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { ExposurePanel, NO_REASONS } from "@/components/panels/ExposurePanel";
import { CONTRACT_NOTE } from "@/features/account-intelligence/View";
import { NAMED_NOTE } from "@/features/genome/View";
import { NO_LATENCY } from "@/features/telemetry/View";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import { featureGroups, suppliedDescriptors } from "@/utils/fingerprints";
import { labelGutter } from "@/visualization/charts/AlignedBars";
import { emergenceLabels, type LabelSpot } from "@/visualization/timeline/emergenceLabels";
import * as B from "./live/backendShapes";

vi.mock("echarts/core", async (original) => ({ ...(await original<typeof import("echarts/core")>()), init: () => ({ setOption() {}, resize() {}, dispose() {} }) }));
vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

function open(path: string, over: Partial<DataSource> = {}) {
  setSource({ ...mockSource, ...over });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<Providers><RouterProvider router={router} /></Providers>);
  return router;
}

beforeEach(() => {
  useInvestigation.getState().reset();
  usePlayback.getState().reset();
});
afterEach(() => {
  cleanup();
  setSource(mockSource);
});

describe("Account Intelligence", () => {
  const detail = (id: string) => B.accountDetail(id) as BackendAccountDetail;
  const accounts: Partial<DataSource> = {
    listAccounts: async (snapshot_id, cursor) =>
      cursor ? { items: [{ ...B.accountRow("SYN-A2"), schema_version: "1.0.0", snapshot_id }], nextCursor: null } : { items: [{ ...B.accountRow("SYN-A1"), schema_version: "1.0.0", snapshot_id }], nextCursor: "SYN-A1" },
    getAccount: async (id) => (id === "SYN-A9" ? undefined : detail(id)),
    listCounterparties: async (id) => ({ items: [B.counterpartyRow(id, "SYN-A2") as BackendCounterparty], nextCursor: null }),
  };

  it("is Unavailable on the fixture, with the reason", async () => {
    open("/accounts");
    expect(await screen.findByText(/the synthetic fixture has no account records/)).toBeTruthy();
  });

  it("lists accounts by page and shows one as supplied", async () => {
    open("/accounts", accounts);
    fireEvent.click(await screen.findByRole("button", { name: "Load more accounts" }));
    const list = within(await screen.findByRole("list", { name: "Accounts at this snapshot" }));
    expect(await list.findByRole("button", { name: "SYN-A2" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Load more accounts" })).toBeNull();

    fireEvent.click(list.getByRole("button", { name: "SYN-A1" }));
    expect(await screen.findByText("0.75")).toBeTruthy();
    expect(screen.getByText(CONTRACT_NOTE)).toBeTruthy();
    const totals = within(screen.getByRole("table", { name: "Transfers of SYN-A1 by currency" }));
    expect(totals.getAllByRole("cell").map((c) => c.textContent)).toEqual(["INR", "2", expect.stringContaining("1,500"), "1", expect.stringContaining("0")]);

    const others = within(await screen.findByRole("table", { name: "Counterparties of SYN-A1" }));
    fireEvent.click(others.getByRole("button", { name: "SYN-A2" }));
    expect(await screen.findByRole("table", { name: "Transfers of SYN-A2 by currency" })).toBeTruthy();
  });

  it("opens an unlisted account by ID, and says so when the API has none", async () => {
    const router = open("/accounts", accounts);
    fireEvent.change(await screen.findByLabelText("Account ID"), { target: { value: " SYN-A9 " } });
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(await screen.findByText(/^The API has no account SYN-A9 at /)).toBeTruthy();
    expect(router.state.location.search).toContain("account_id=SYN-A9");
  });

  it("shows a missing score and role as not stored, never 0", async () => {
    open("/accounts?account_id=SYN-A1", { ...accounts, getAccount: async (id) => ({ ...detail(id), risk_score: null, account_role: null, activity_by_currency: [] }) });
    expect(await screen.findAllByText("None stored at this snapshot")).toHaveLength(2);
    expect(screen.getByText(/^No transfers stored for this account up to/)).toBeTruthy();
  });
});

describe("Telemetry and run context", () => {
  it("shows the API's figures, and an unmeasured latency as Unavailable", async () => {
    open("/telemetry", { getEngineTelemetry: async () => B.telemetryRow() as BackendTelemetry });
    const list = within(await screen.findByLabelText("API telemetry"));
    expect(list.getByText("1,234")).toBeTruthy();
    expect(list.getAllByText(NO_LATENCY)).toHaveLength(2);
    cleanup();
    open("/telemetry", { getEngineTelemetry: async () => B.telemetryRow({ p50: 0, p95: 227 }) as BackendTelemetry });
    expect(await screen.findByText("227 ms")).toBeTruthy();
    expect(screen.getByText("0 ms")).toBeTruthy(); // measured, and under a millisecond
  });

  it("shows each run's context, or that the API sent none", async () => {
    open("/benchmarks?case_id=CASE-001", { getAfceRunContext: async (id) => (id === "R-001" ? B.runContext : undefined) });
    const known = within(await screen.findByRole("region", { name: "Run context of R-001" }));
    expect(await known.findByText("stratum-cli")).toBeTruthy();
    const other = within(screen.getByRole("region", { name: "Run context of SYN-R-002" }));
    expect(await other.findByText("Unavailable: the API sent none")).toBeTruthy();
  });

  it("gives the reason when run context is Unavailable", async () => {
    open("/benchmarks?case_id=CASE-001", { getAfceRunContext: () => Promise.reject(new Unavailable("Run context", "not today")) });
    expect((await screen.findAllByText("Unavailable: not today")).length).toBeGreaterThan(0);
  });
});

describe("Aegis reasons", () => {
  it("shows coded reasons and uncertainties as supplied, and keeps the caution", () => {
    render(<Providers><ExposurePanel assessments={[B.bystanderRow("SYN-A1") as BackendBystanderAssessment]} /></Providers>);
    expect(screen.getByText("2 of 3 current payers outside this flow.")).toBeTruthy();
    expect(screen.getByText("payers_outside_flow")).toBeTruthy();
    expect(screen.getByText("No verified forwarding links. Forwarding is unknown.")).toBeTruthy();
    expect(screen.getByText(/^Possible bystander\. Preliminary/)).toBeTruthy();
    expect(screen.getByText("Review required")).toBeTruthy();
    expect(screen.getByText(/^Exposure is not involvement/)).toBeTruthy();
  });

  it("says when none were supplied", () => {
    render(<Providers><ExposurePanel assessments={[B.bystanderRow("SYN-A1", false) as BackendBystanderAssessment]} /></Providers>);
    expect(screen.getByText(NO_REASONS)).toBeTruthy();
    expect(screen.queryByText("Outlook")).toBeNull();
  });
});

describe("Genome feature names", () => {
  const fp = (ring: string, over: Partial<BackendFingerprint> = {}): BackendFingerprint => ({
    schema_version: "1.0.0", ring_id: ring, snapshot_id: "S3", descriptor_version: "genome-1", vector: [3, 0.33, 625, 1], descriptors: B.DESCRIPTORS, ...over,
  });

  it("uses names only when they cover every position and every ring agrees", () => {
    expect(suppliedDescriptors([fp("A"), fp("B")])).toEqual(B.DESCRIPTORS);
    expect(suppliedDescriptors([fp("A"), fp("B", { descriptors: undefined })])).toBeNull();
    expect(suppliedDescriptors([fp("A", { vector: [1, 2] })])).toBeNull();
    expect(suppliedDescriptors([fp("A"), fp("B", { descriptors: B.DESCRIPTORS.map((d) => ({ ...d, unit: "count" })) })])).toBeNull();
    expect(suppliedDescriptors([])).toBeNull();
  });

  it("gives each unit its own axis and keeps every position", () => {
    const groups = featureGroups(4, B.DESCRIPTORS);
    expect(groups.map((g) => [g.unit, g.positions])).toEqual([["count", [0]], ["ratio", [1, 3]], ["minor_units", [2]]]);
    expect(featureGroups(2, null)).toEqual([{ unit: null, positions: [0, 1], labels: ["feature 1 (unlabelled)", "feature 2 (unlabelled)"] }]);
  });

  it("makes room for long names without taking over the chart", () => {
    expect(labelGutter(["feature 1 (unlabelled)"], 600)).toBe(156);
    expect(labelGutter(["attributed boundary retention ratio"], 600)).toBeGreaterThanOrEqual(35 * 6);
    expect(labelGutter(["x".repeat(200)], 600)).toBe(270);
  });

  it("draws one chart per unit with the supplied names", async () => {
    open("/genome", { listFingerprints: async () => [fp("SYN-R1")] });
    expect(await screen.findByText(new RegExp(NAMED_NOTE.slice(0, 30)))).toBeTruthy();
    expect(screen.getByRole("img", { name: /^Descriptor values, genome-1, ratio\. 2 positions for SYN-R1/ })).toBeTruthy();
    expect(screen.getByRole("img", { name: /^Descriptor values, genome-1, minor_units\. 1 positions/ })).toBeTruthy();
    expect(screen.getByText("attributed boundary retention ratio")).toBeTruthy();
    await waitFor(() => expect(screen.queryByText(/unlabelled/)).toBeNull());
  });
});

describe("Chronos label layout", () => {
  const place = (estimatedX: number, detectedX: number) => emergenceLabels({ estimatedX, detectedX, estimatedW: 95, detectedW: 87, left: 96, right: 700 });
  const box = (s: LabelSpot, w: number) => (s.anchor === "end" ? [s.x - w, s.x] : [s.x, s.x + w]) as [number, number];

  it("keeps the usual places when there is room", () => {
    expect(place(300, 500)).toEqual({ estimated: { x: 290, anchor: "end", row: 0 }, detected: { x: 510, anchor: "start", row: 0 } });
  });

  it("never covers the lane names, the edge or the other label, wherever the marks are", () => {
    for (let e = 96; e <= 680; e += 4) {
      for (let d = e; d <= 680; d += 4) {
        const { estimated, detected } = place(e, d);
        const a = box(estimated, 95);
        const b = box(detected, 87);
        expect(a[0]).toBeGreaterThanOrEqual(96);
        expect(b[1]).toBeLessThanOrEqual(700);
        if (estimated.row === detected.row) expect(a[1] <= b[0] || b[1] <= a[0]).toBe(true);
      }
    }
  });
});
