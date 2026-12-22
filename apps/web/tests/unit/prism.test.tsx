/** Prism: review and submit, one ID per scenario, the baseline never changes, and answers tied to their case and run. */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { CounterfactualRequest, CounterfactualResult } from "@/api/generated/contracts";
import { setSource } from "@/api/client";
import { mockSource } from "@/api/mockSource";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { HYPOTHETICAL, NO_DELTAS, scenarioMarks } from "@/features/prism/View";
import * as fx from "@/mocks/fixtures/syntheticDemo";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import { buildGraphVM, withRun } from "@/visualization/graph/viewModel";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

const list = () => within(screen.getByRole("list", { name: "Scenarios" }));

async function open() {
  const router = createMemoryRouter(routes, { initialEntries: ["/prism?case_id=CASE-001"] });
  render(<Providers><RouterProvider router={router} /></Providers>);
  await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-001"));
  await screen.findByText("Accounts to exclude from run R-001");
}

/** Ticks the accounts, reviews, and returns what the review shows before submitting. */
async function submit(accounts: string[]) {
  const form = await screen.findByRole("form", { name: "Pick accounts to exclude" });
  for (const a of accounts) fireEvent.click(within(form).getByRole("checkbox", { name: new RegExp(`^${a}(, in ring)?$`) }));
  fireEvent.click(within(form).getByRole("button", { name: "Review request" }));
  const review = screen.getByRole("group", { name: "Review request" });
  const shown = review.textContent ?? "";
  fireEvent.click(within(review).getByRole("button", { name: "Submit scenario" }));
  return shown;
}

/** A source whose counterfactual answers wait until released. */
function holdAnswers() {
  const held: (() => Promise<void>)[] = [];
  setSource({
    ...mockSource,
    submitCounterfactual: (req: CounterfactualRequest) =>
      new Promise<CounterfactualResult | undefined>((resolve) => held.push(async () => resolve(await mockSource.submitCounterfactual(req)))),
  });
  /** Lets every held answer arrive, and waits until it has. */
  return () => act(async () => void (await Promise.all(held.splice(0).map((release) => release()))));
}

beforeEach(() => {
  useInvestigation.getState().reset();
  usePlayback.getState().reset();
});
afterEach(() => {
  cleanup();
  setSource(mockSource);
});

describe("Prism", { timeout: 15_000 }, () => {
  it("sends exactly the reviewed request and draws the hypothetical from the supplied result only", async () => {
    await open();
    const shown = await submit(["M"]);
    expect(shown).toContain("scenario_idSYN-CF-1");
    expect(shown).toContain("run_idR-001");
    expect(shown).toContain("excluded_account_idsM");

    expect(await list().findByText("Result · simulated run SYN-R-901")).toBeTruthy();
    const result = await screen.findByLabelText("Counterfactual result");
    expect(within(result).getByText("SYN-R-901")).toBeTruthy();
    expect(within(result).getByText("B, M")).toBeTruthy();
    expect(within(result).getByText("Not supplied")).toBeTruthy();
    expect(screen.getAllByText(HYPOTHETICAL).length).toBeGreaterThan(0);
    expect(screen.getByText(NO_DELTAS)).toBeTruthy();
    expect(await screen.findByRole("button", { name: "Account M, excluded and listed as affected in scenario SYN-CF-1" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Account B, listed as affected in scenario SYN-CF-1" })).toBeTruthy();
    expect(screen.getByLabelText(/^Hypothetical scenario SYN-CF-1, simulated run SYN-R-901/)).toBeTruthy();
  });

  it("keeps each scenario's own ID, and shows Unavailable, not a graph, for a selection with no result", async () => {
    await open();
    await submit(["M"]);
    await list().findByText("Result · simulated run SYN-R-901");
    await submit(["C", "D"]);
    expect(await screen.findByText("Unavailable", { selector: "p" })).toBeTruthy();
    expect(screen.getByText(/No counterfactual result for run R-001 excluding C, D/)).toBeTruthy();
    expect(screen.queryByLabelText(/^Hypothetical scenario/)).toBeNull();

    const items = list().getAllByRole("button");
    expect(items.map((b) => b.textContent)).toEqual([
      expect.stringMatching(/^SYN-CF-2Excludes C, D · run R-001Unavailable$/),
      expect.stringMatching(/^SYN-CF-1Excludes M · run R-001Result · simulated run SYN-R-901$/),
    ]);
    fireEvent.click(list().getByRole("button", { name: /^SYN-CF-1/ }));
    expect(await screen.findByLabelText(/^Hypothetical scenario SYN-CF-1, simulated run SYN-R-901/)).toBeTruthy();
  });

  it("never changes the baseline", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: "Show tables" }));
    const baseline = () => screen.getByRole("table", { name: "Transfers in baseline run R-001" }).textContent;
    await screen.findByRole("table", { name: "Transfers in baseline run R-001" });
    const before = baseline();
    expect(before).toContain("₹4,40,000.00");
    expect(before).toContain("TX-0015");
    await submit(["C"]);
    const hypothetical = await screen.findByRole("table", { name: "Transfers in simulated run SYN-R-902" });
    expect(baseline()).toBe(before);
    // TX-0005 goes to the excluded account C: the simulated run attributes nothing to it; the baseline still does.
    const row = (table: HTMLElement) => within(table).getByRole("button", { name: "TX-0005" }).closest("tr")!.textContent;
    expect(row(hypothetical)).toContain("Not attributed");
    expect(row(screen.getByRole("table", { name: "Transfers in baseline run R-001" }))).not.toContain("Not attributed");
  });

  it("does not show a scenario against another run, and has no result at 10:40", async () => {
    await open();
    await submit(["M"]);
    await list().findByText("Result · simulated run SYN-R-901");
    fireEvent.click(screen.getByRole("button", { name: /^S2 / }));
    expect(await screen.findByText("Scenario SYN-CF-1 belongs to run R-001")).toBeTruthy();
    expect(screen.getByText(/The baseline shows run SYN-R-002 now/)).toBeTruthy();
    expect(screen.queryByLabelText(/^Hypothetical scenario/)).toBeNull();
    expect(list().getByText(/Excludes M · run R-001 \(not the baseline now\)/)).toBeTruthy();

    await screen.findByText("Accounts to exclude from run SYN-R-002");
    await submit(["M"]);
    expect(await screen.findByText("Unavailable", { selector: "p" })).toBeTruthy();
    await submit(["C"]);
    await waitFor(() => expect(list().getAllByText("Unavailable")).toHaveLength(2));
  });

  it("ignores a result that arrives after the run changed", async () => {
    const release = holdAnswers();
    await open();
    await submit(["M"]);
    expect(await screen.findByText("Waiting for the result of SYN-CF-1…")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^S2 / }));
    await screen.findByText("Accounts to exclude from run SYN-R-002");
    await release();
    expect(await list().findByText("Result ignored")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^S3 / }));
    expect(await screen.findByText("Result ignored", { selector: "p" })).toBeTruthy();
    expect(screen.getByText(/It arrived after the baseline run changed to SYN-R-002/)).toBeTruthy();
    expect(screen.queryByLabelText(/^Hypothetical scenario/)).toBeNull();
  });

  it("ignores a result that arrives after the case changed", async () => {
    const release = holdAnswers();
    await open();
    await submit(["M"]);
    await screen.findByText("Waiting for the result of SYN-CF-1…");
    act(() => useInvestigation.getState().openCase({ caseId: "CASE-002", ringId: "SYN-C2" }));
    expect(useInvestigation.getState().scenarioId).toBeNull();
    await release();
    act(() => useInvestigation.getState().openCase({ caseId: "CASE-001", ringId: "SYN-C1", runId: "R-001", snapshotId: "S3" }));
    expect(await list().findByText("Result ignored")).toBeTruthy();
    fireEvent.click(list().getByRole("button", { name: /^SYN-CF-1/ }));
    expect(await screen.findByText(/It arrived after the case changed to CASE-002/)).toBeTruthy();
  });
});

describe("the hypothetical graph", () => {
  it("is a new graph with the simulated run's amounts and no scores; the baseline object is untouched", () => {
    const base = buildGraphVM({ transactions: fx.transactions, riskScores: fx.riskScores, allocations: fx.flowAllocations.filter((a) => a.run_id === "R-001") });
    const copy = structuredClone(base);
    const hypo = withRun(base, fx.counterfactualAllocations.filter((a) => a.run_id === "SYN-R-902"));
    expect(base).toEqual(copy);
    expect(hypo.nodes.every((n) => n.riskScore === undefined && n.role === undefined)).toBe(true);
    expect(hypo.edges.find((e) => e.id === "TX-0005")!.allocatedMinor).toBeUndefined();
    expect(hypo.edges.find((e) => e.id === "TX-0015")!.allocatedMinor).toBe(23_000_000);
    expect(base.edges.find((e) => e.id === "TX-0015")!.allocatedMinor).toBe(40_000_000);
  });

  it("marks excluded and affected accounts with text, not colour alone", () => {
    const marks = scenarioMarks("SYN-CF-1", ["M"], ["B", "M"]);
    expect(marks.get("M")).toMatchObject({ badge: "EXCL", label: "excluded and listed as affected in scenario SYN-CF-1" });
    expect(marks.get("B")).toMatchObject({ badge: "AFF", label: "listed as affected in scenario SYN-CF-1" });
    expect(marks.has("C")).toBe(false);
  });
});
