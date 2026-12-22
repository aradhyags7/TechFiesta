/** Aegis: exposure layer and panel, its wording, the run it follows, and the review sent as feedback. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

const panel = () => within(screen.getByRole("list", { name: "Bystander assessments" }));

async function open() {
  const router = createMemoryRouter(routes, { initialEntries: ["/aegis?case_id=CASE-001"] });
  render(<Providers><RouterProvider router={router} /></Providers>);
  await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-001"));
}

beforeEach(() => {
  useInvestigation.getState().reset();
  usePlayback.getState().reset();
});
afterEach(() => {
  cleanup();
  setSource(mockSource);
});

describe("Aegis", () => {
  it("shows the supplied fields, the unresolved evidence and that exposure is not involvement", async () => {
    await open();
    await screen.findByRole("list", { name: "Bystander assessments" });
    expect(panel().getByRole("button", { name: "Account M" })).toBeTruthy();
    expect(panel().getByText("₹2,000.00")).toBeTruthy();
    expect(panel().getByText("R-001")).toBeTruthy();
    expect(panel().getByText("Review required")).toBeTruthy();
    expect(await panel().findByText("EV-005 · unresolved reference")).toBeTruthy();
    expect(panel().getByText("Exposure is not involvement. It does not show that this account took part.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Account M, exposure ₹2,000.00, review required" })).toBeTruthy();
  });

  it("follows the run the replay has reached", async () => {
    await open();
    await screen.findByRole("list", { name: "Bystander assessments" });
    fireEvent.click(screen.getByRole("button", { name: /^S2 / }));
    expect(await screen.findByText("No bystander assessment in run SYN-R-002")).toBeTruthy();
    expect(screen.queryByRole("form", { name: "Reviewer decision" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^Account M, exposure/ })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /^S1 / }));
    expect(await screen.findByText("No AFCE run up to 10:15:00 UTC")).toBeTruthy();
  });

  it("sends the review as feedback on the case, and says it is not a decision on the account", async () => {
    const sent: Feedback[] = [];
    const ack: AuditEvent = {
      schema_version: "1.0.0",
      event_id: "AUD-AEGIS",
      case_id: "CASE-001",
      actor_id: "reviewer-demo",
      action: "feedback:clear",
      timestamp: "2026-01-01T11:05:00Z",
    };
    setSource({ ...mockSource, submitFeedback: async (fb) => (sent.push(fb), ack) });
    await open();
    const form = within(await screen.findByRole("form", { name: "Reviewer decision" }));
    expect(form.getByText(/^This is a decision on case CASE-001, not on bystander account M\./)).toBeTruthy();
    expect(form.getByText("No account action is taken.")).toBeTruthy();
    expect(form.getByText(/Bystander review values are awaiting Shrikar \(H-010\)/)).toBeTruthy();
    expect(form.getAllByRole("radio").map((r) => r.parentElement!.textContent)).toEqual(["Approve", "Clear"]);

    fireEvent.change(form.getByLabelText("Reviewer ID"), { target: { value: "reviewer-demo" } });
    fireEvent.click(form.getByLabelText("Clear"));
    fireEvent.click(form.getByRole("button", { name: "Record decision" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(Object.keys(sent[0]!).sort()).toEqual([...feedbackSchema.required].sort()); // nothing about the account
    expect(sent[0]).toMatchObject({ case_id: "CASE-001", decision: "clear", reviewer_id: "reviewer-demo" });
    expect(await screen.findByText("AUD-AEGIS")).toBeTruthy();
  });
});
