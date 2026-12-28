/** ReportMount: fetches, checks, and renders the active case's validated report. */
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setSource } from "@/api/client";
import type { Report } from "@/api/generated/contracts";
import { mockSource } from "@/api/mockSource";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { reports } from "@/mocks/fixtures/syntheticDemo";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

async function open(caseId: string) {
  const router = createMemoryRouter(routes, { initialEntries: [`/reports?case_id=${caseId}`] });
  render(<Providers><RouterProvider router={router} /></Providers>);
  await waitFor(() => expect(useInvestigation.getState().caseId).toBe(caseId));
}

describe("ReportMount", () => {
  beforeEach(() => {
    useInvestigation.getState().reset();
    usePlayback.getState().reset();
    setSource(mockSource);
  });
  afterEach(() => {
    cleanup();
    setSource(mockSource);
  });

  it("renders the validated fixture report for CASE-001", async () => {
    await open("CASE-001");
    // Samruddhi's ReportView, which loads each evidence record itself.
    expect(await screen.findByText("Generated 2026-01-01 11:05:00 UTC")).toBeTruthy();
    const ledger = screen.getByRole("heading", { name: "Evidence ledger (4 IDs)" }).closest("section")!;
    const table = within(await within(ledger).findByRole("table"));
    expect(screen.queryByText(/Report view not mounted/)).toBeNull();
    expect(screen.getByText(reports[0]!.summary)).toBeTruthy();
    for (const id of reports[0]!.evidence_ids) {
      expect(table.getByText(id)).toBeTruthy();
    }
  });

  it("says when a case has no report", async () => {
    await open("CASE-002");
    expect(await screen.findByText("No report supplied for CASE-002.")).toBeTruthy();
  });

  it("names every problem with an invalid payload and does not pass it on", async () => {
    // Test-only payload: wrong case, duplicate evidence, empty summary, local time, extra field.
    const bad = { ...reports[0]!, case_id: "CASE-009", evidence_ids: ["EV-001", "EV-001"], summary: "", generated_at: "2026-01-01T11:05:00+05:30", report_id: "X" } as unknown as Report;
    setSource({ ...mockSource, getReport: async () => bad });
    await open("CASE-001");
    const alert = within(await screen.findByRole("alert"));
    for (const p of ["report_id is not allowed", "case_id is CASE-009, not CASE-001", "evidence_ids has duplicates", "summary is empty", "generated_at is not a UTC time"]) {
      expect(alert.getByText(p)).toBeTruthy();
    }
    expect(screen.queryByText(/Generated /)).toBeNull();
  });
});
