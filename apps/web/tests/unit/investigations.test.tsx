/** Investigations view and what the inspector shows during a replay, through the real routes. */
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import feedbackSchema from "../../../../contracts/schemas/v1/investigation/feedback.schema.json";
import type { AuditEvent, Feedback } from "@/api/generated/contracts";
import { setSource } from "@/api/client";
import { mockSource } from "@/api/mockSource";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

const store = () => useInvestigation.getState();
const inspector = () => within(screen.getByRole("complementary", { name: "Context inspector" }));

async function open(url: string, caseId: string) {
  const router = createMemoryRouter(routes, { initialEntries: [`${url}?case_id=${caseId}`] });
  render(<Providers><RouterProvider router={router} /></Providers>);
  await waitFor(() => expect(store().caseId).toBe(caseId));
  return router;
}

beforeEach(() => {
  store().reset();
  usePlayback.getState().reset();
});
afterEach(() => {
  cleanup();
  setSource(mockSource);
});

describe("reviewer decision", () => {
  const form = () => screen.findByRole("form", { name: "Reviewer decision" });
  const fill = async (decision: string, reviewer = " reviewer-demo ") => {
    const f = within(await form());
    fireEvent.change(f.getByLabelText("Reviewer ID"), { target: { value: reviewer } });
    fireEvent.click(f.getByLabelText(decision));
    fireEvent.click(f.getByRole("button", { name: "Record decision" }));
    return f;
  };

  it("offers only Approve and Clear, and says that no account action is taken", async () => {
    await open("/investigations", "CASE-001");
    const f = within(await form());
    expect(f.getAllByRole("radio").map((r) => r.parentElement!.textContent)).toEqual(["Approve", "Clear"]);
    expect(f.getByText("No account action is taken.")).toBeTruthy();
    expect(f.getByRole("group", { name: "Reviewer decision, no account action" })).toBeTruthy();
    expect(f.getByRole<HTMLButtonElement>("button", { name: "Record decision" }).disabled).toBe(true);
  });

  it("sends a contract-shaped record and shows the audit event it gets back", async () => {
    const sent: Feedback[] = [];
    const ack: AuditEvent = {
      schema_version: "1.0.0",
      event_id: "AUD-TEST",
      case_id: "CASE-001",
      actor_id: "reviewer-demo",
      action: "feedback:clear",
      timestamp: "2026-01-02T00:00:00Z",
    };
    setSource({ ...mockSource, submitFeedback: async (fb) => (sent.push(fb), ack) });
    const router = await open("/investigations", "CASE-001");
    const f = await fill("Clear");
    expect(await f.findByText("AUD-TEST")).toBeTruthy();
    expect(f.getByText("feedback:clear")).toBeTruthy();
    expect(f.getByText("Synthetic: nothing was saved")).toBeTruthy();
    expect(sent).toHaveLength(1);
    expect(Object.keys(sent[0]!).sort()).toEqual([...feedbackSchema.required].sort());
    expect(sent[0]).toMatchObject({ case_id: "CASE-001", decision: "clear", reviewer_id: "reviewer-demo" });
    expect(sent[0]!.reviewed_at).toMatch(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/);
    expect(router.state.location.search).toBe("?case_id=CASE-001"); // the reviewer never reaches the URL
  });

  it("does not carry a decision or acknowledgement to another case", async () => {
    const router = await open("/investigations", "CASE-001");
    const f = await fill("Approve");
    await f.findByText("Audit event received", undefined, { timeout: 2000 });
    await act(() => router.navigate("/investigations?case_id=CASE-002"));
    await screen.findByText("Reviewer decision for CASE-002");
    const next = within(await form());
    expect(next.queryByText("Audit event received")).toBeNull();
    expect(next.getAllByRole<HTMLInputElement>("radio").some((r) => r.checked)).toBe(false);
    expect(next.getByLabelText<HTMLInputElement>("Reviewer ID").value).toBe(" reviewer-demo ");
  });

  it("says when a decision was not recorded", async () => {
    setSource({ ...mockSource, submitFeedback: async () => Promise.reject(new Error("offline")) });
    await open("/investigations", "CASE-001");
    const f = await fill("Approve");
    expect((await f.findByRole("alert")).textContent).toContain("was not recorded");
    expect(f.queryByText("Audit event received")).toBeNull();
  });
});

describe("evidence", () => {
  it("lists unresolved references and selects the ones that resolve", async () => {
    await open("/investigations", "CASE-002");
    const main = within(screen.getByRole("main"));
    expect(await main.findByText("EV-005 · unresolved reference")).toBeTruthy();
    fireEvent.click(main.getByRole("button", { name: /^EV-004/ }));
    expect(store().selection).toEqual({ kind: "evidence", id: "EV-004" });
    expect(await inspector().findByRole("heading", { name: "EV-004" })).toBeTruthy();
    fireEvent.click(await inspector().findByRole("button", { name: /^TX-0016/ }));
    expect(store().selection).toEqual({ kind: "transaction", id: "TX-0016" });
  });
});

describe("a case during a replay", () => {
  const seek = (time: string) => act(() => void usePlayback.getState().seek(`2026-01-01T${time}:00Z`));

  it("shows nothing the replay has not reached", async () => {
    await open("/explorer", "CASE-001");
    act(() => store().select({ kind: "transaction", id: "TX-0011" }));
    expect(await inspector().findByText("AL-005")).toBeTruthy();
    expect(await screen.findByText("Ring SYN-C1 · snapshot S3")).toBeTruthy();

    seek("10:35");
    expect(await screen.findByText("Ring SYN-C1 has no record up to 10:35:00 UTC")).toBeTruthy();
    expect(inspector().queryByText("AL-005")).toBeNull(); // the run analysed the 11:00 snapshot
    expect(inspector().getByText("Run is after the replay time")).toBeTruthy();

    seek("10:40"); // the synthetic run and roles on the 10:40 snapshot
    expect(await screen.findByText("Ring SYN-C1 · snapshot S2")).toBeTruthy();
    expect(await inspector().findByText("SYN-AL-204")).toBeTruthy();
    expect(inspector().queryByText("AL-005")).toBeNull();
    act(() => store().select({ kind: "account", id: "B" }));
    expect(await inspector().findByText("0.64")).toBeTruthy(); // the 10:40 role confidence, not 0.82
    act(() => store().select({ kind: "transaction", id: "TX-0015" }));
    expect(inspector().getByText("Transaction TX-0015 is after the replay time")).toBeTruthy();
    act(() => store().select({ kind: "case", id: "CASE-001" }));
    expect(await inspector().findByText("EV-003 · after the replay time")).toBeTruthy();

    seek("10:15");
    expect(await screen.findByText("Ring SYN-C1 has no record up to 10:15:00 UTC")).toBeTruthy();
    seek("11:00");
    expect(await screen.findByText("Ring SYN-C1 · snapshot S3")).toBeTruthy();
  });
});
