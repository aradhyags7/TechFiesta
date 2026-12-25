/** Try again beside "Unavailable" when live /snapshots failed or is unusable. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setSource } from "@/api/client";
import { notServed, Unavailable } from "@/api/http";
import { createHttpSource } from "@/api/httpSource";
import { mockSource } from "@/api/mockSource";
import { useSnapshots } from "@/api/queries";
import { ErrorState } from "@/components/feedback/Provenance";
import { SnapshotsRetry } from "@/components/feedback/SnapshotsRetry";
import * as B from "./backendShapes";

/** A snapshot as the v1 contract has it, plus the dataset the rings and scores routes need. */
const contractSnapshot = (snapshot_id: string) => ({ schema_version: "1.0.0", snapshot_id, graph_id: "SYN-G1", as_of: "2026-01-01T10:00:00Z", dataset_id: "SYN-D1" });

let snapshotsBody: () => Response;
let snapshotCalls: number;
beforeEach(() => {
  snapshotCalls = 0;
  snapshotsBody = () => B.json(B.page([B.snapshotRow("SYN-S1")]));
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string) => {
      const url = new URL(input, "http://localhost");
      if (url.pathname === "/api/v1/snapshots") {
        snapshotCalls++;
        return snapshotsBody();
      }
      if (url.pathname === "/api/v1/rings/SYN-R1/roles") return B.json(B.page([B.roleRow("SYN-A1")]));
      // Served, but with a row outside the v1 contract: Unavailable, and not from /snapshots.
      if (url.pathname === "/api/v1/transactions") return B.json(B.page([{ schema_version: "1.0.0", transaction_id: "BAD" }]));
      return B.json(B.apiError("not_found", `Route '${url.pathname}' not found`), 404);
    }),
  );
});
afterEach(() => {
  cleanup();
  setSource(mockSource);
  vi.unstubAllGlobals();
});

const failure = (p: Promise<unknown>) => p.then(() => null, (e: unknown) => e as Unavailable);

describe("which Unavailable answers can be retried", () => {
  it("those from the kept /snapshots answer, and no others", async () => {
    const src = createHttpSource();
    expect((await failure(src.listSnapshots()))?.retryable).toBe(true);
    expect((await failure(src.listAccountRoles("SYN-R1", "SYN-S1")))?.retryable).toBe(false);
    const tx = await failure(src.listTransactions({}));
    expect(tx).toBeInstanceOf(Unavailable);
    expect(tx?.retryable).toBe(false);
    expect(notServed("X").retryable).toBe(false);
  });

  it("an unusable row set fails rings and risk scores as retryable too", async () => {
    snapshotsBody = () => B.json(B.page([{ snapshot_id: "SYN-S1" }]));
    const src = createHttpSource();
    for (const ask of [() => src.listCandidateRings(), () => src.listRiskScores(["SYN-A1"]), () => src.listSnapshots()]) {
      const e = await failure(ask());
      expect(e).toBeInstanceOf(Unavailable);
      expect(e!.retryable).toBe(true);
    }
  });
});

describe("ErrorState", () => {
  it("offers Try again for a retryable Unavailable, which forgets the kept answer and retries", () => {
    const refresh = vi.fn();
    const onRetry = vi.fn();
    setSource({ ...mockSource, mode: "live", label: "Live API", refresh });
    render(<ErrorState what="snapshots" onRetry={onRetry} error={new Unavailable("Snapshots", "the response missing graph_id", { retryable: true })} />);
    expect(screen.getByText("Unavailable")).toBeTruthy();
    expect(screen.getByText("Snapshots: the response missing graph_id")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});

describe("SnapshotsRetry beside an inline Unavailable", () => {
  function Probe() {
    const q = useSnapshots();
    return (
      <p>
        {q.isError ? "snapshots: Unavailable" : q.isSuccess ? `snapshots: ${q.data.length}` : "loading"} <SnapshotsRetry />
      </p>
    );
  }
  const mount = () =>
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <Probe />
      </QueryClientProvider>,
    );

  it("shows after an unusable answer, asks again on click, and goes once the answer is usable", async () => {
    setSource(createHttpSource());
    mount();
    const retry = await screen.findByRole("button", { name: "Try again: snapshots" });
    expect(screen.getByText(/snapshots: Unavailable/)).toBeTruthy();
    expect(snapshotCalls).toBe(1);
    snapshotsBody = () => B.json(B.page([contractSnapshot("SYN-S1")]));
    fireEvent.click(retry);
    await waitFor(() => expect(screen.getByText(/snapshots: 1/)).toBeTruthy());
    expect(snapshotCalls).toBe(2);
    expect(screen.queryByRole("button", { name: "Try again: snapshots" })).toBeNull();
  });

  it("shows after a failed answer (an API error) as well", async () => {
    snapshotsBody = () => B.json(B.apiError("internal", "boom"), 503);
    setSource(createHttpSource());
    mount();
    expect(await screen.findByRole("button", { name: "Try again: snapshots" })).toBeTruthy();
  });

  it("is not fetched again when another view mounts; Try again fetches it", async () => {
    const live = createHttpSource();
    const listSnapshots = vi.fn(() => live.listSnapshots());
    setSource({ ...live, listSnapshots });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { rerender } = render(<QueryClientProvider client={qc}><Probe /></QueryClientProvider>);
    await screen.findByRole("button", { name: "Try again: snapshots" });
    expect(listSnapshots).toHaveBeenCalledTimes(1);
    // More views reading snapshots, as when the inspector shows its retry beside a row.
    rerender(<QueryClientProvider client={qc}><Probe /><Probe /><Probe /></QueryClientProvider>);
    expect(await screen.findAllByRole("button", { name: "Try again: snapshots" })).toHaveLength(3);
    await new Promise((r) => setTimeout(r, 50));
    expect(listSnapshots).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getAllByRole("button", { name: "Try again: snapshots" })[0]!);
    await waitFor(() => expect(listSnapshots).toHaveBeenCalledTimes(2));
  });

  it("is absent in fixture mode", async () => {
    setSource(mockSource);
    mount();
    await screen.findByText(/snapshots: \d+/);
    expect(screen.queryByRole("button", { name: "Try again: snapshots" })).toBeNull();
  });
});
