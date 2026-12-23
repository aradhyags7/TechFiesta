/** Ring views without a ring: "No case open" only when no case is open (live API shapes). */
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setSource } from "@/api/client";
import { createHttpSource } from "@/api/httpSource";
import { mockSource } from "@/api/mockSource";
import { NoRing } from "@/components/feedback/NoRing";
import { useInvestigation } from "@/stores/investigation";
import * as B from "./backendShapes";

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const url = new URL(input, "http://localhost");
      // As GET /api/v1/cases/{id} answers for a run that found no ring and no evidence.
      if (url.pathname === "/api/v1/cases/SYN-CASE-EMPTY") {
        return B.json({ schema_version: "1.0.0", case_id: "SYN-CASE-EMPTY", ring_ids: [], evidence_ids: [], status: "open", run_id: "SYN-RUN-EMPTY" });
      }
      if (url.pathname === "/api/v1/snapshots") return B.json(B.page([]));
      return B.json(B.apiError("not_found", `Case '${url.pathname.split("/").pop()}' not found`), 404);
    }),
  );
  setSource(createHttpSource());
});
afterEach(() => {
  cleanup();
  setSource(mockSource);
  useInvestigation.getState().reset();
  vi.unstubAllGlobals();
});

const show = (caseId: string | null) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <NoRing caseId={caseId} />
    </QueryClientProvider>,
  );

describe("NoRing", () => {
  it("says no case is open only when none is", () => {
    show(null);
    expect(screen.getByText("No case open")).toBeTruthy();
  });

  it("says an open case names no ring, not that no case is open", async () => {
    useInvestigation.getState().openCase({ caseId: "SYN-CASE-EMPTY", ringId: null });
    show("SYN-CASE-EMPTY");
    expect(screen.getByText("Opening case SYN-CASE-EMPTY…")).toBeTruthy();
    expect(await screen.findByText("Case SYN-CASE-EMPTY names no candidate ring")).toBeTruthy();
    expect(screen.queryByText("No case open")).toBeNull();
  });

  it("says when the source has no such case", async () => {
    show("SYN-CASE-GONE");
    expect(await screen.findByText("Case SYN-CASE-GONE was not found")).toBeTruthy();
  });
});
