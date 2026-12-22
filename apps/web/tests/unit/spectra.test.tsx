/** Spectra: display-only role counts, and roles (unknown included) that can be selected. */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Providers } from "@/app/providers";
import { routes } from "@/app/router";
import { accountRoles, candidateRings } from "@/mocks/fixtures/syntheticDemo";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";
import { accountsWithRole, roleCounts } from "@/utils/roleCounts";
import { nodeLabel } from "@/visualization/graph/nodeStyle";

vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));

const rolesAt = (snapshot: string) => accountRoles.filter((r) => r.ring_id === "SYN-C1" && r.snapshot_id === snapshot);
const membersAt = (snapshot: string) => candidateRings.find((r) => r.ring_id === "SYN-C1" && r.snapshot_id === snapshot)?.account_ids;

describe("roleCounts", () => {
  it("counts supplied role records per role, zeros included once records exist", () => {
    const c = roleCounts(rolesAt("S3"), membersAt("S3"))!;
    expect(c.byRole).toEqual({ collector: 0, distributor: 1, pass_through: 2, consolidator: 1, exit: 1, coordinator: 0, bystander: 1, unknown: 1 });
    expect(c.withoutRole).toBe(0);
  });

  it("is Unavailable, not zeros, for a snapshot with no role records", () => {
    expect(roleCounts([], membersAt("S2"))).toBeNull();
  });

  it("counts ring members without a record, and cannot without a ring record", () => {
    const withoutE = rolesAt("S2").filter((r) => r.account_id !== "E");
    expect(roleCounts(withoutE, membersAt("S2"))!.withoutRole).toBe(1);
    expect(roleCounts(rolesAt("S2"), undefined)!.withoutRole).toBeNull();
    expect(accountsWithRole("none", withoutE, membersAt("S2"))).toEqual(["E"]);
    expect(accountsWithRole("unknown", rolesAt("S3"), membersAt("S3"))).toEqual(["A"]);
  });

  it("draws the supplied role unknown and a missing role differently", () => {
    const base = { id: "A", degree: 1 };
    expect(nodeLabel({ ...base, role: "unknown" }, "role")).toBe("? A");
    expect(nodeLabel(base, "role")).toBe("— A");
  });
});

describe("Spectra view", () => {
  const legend = () => within(screen.getByRole("table", { name: "Roles in ring SYN-C1 by snapshot" }));
  const inspector = () => within(screen.getByRole("complementary", { name: "Context inspector" }));
  const row = (label: string) => legend().getByRole("button", { name: `Select role ${label}` }).closest("tr")!;

  async function open() {
    const router = createMemoryRouter(routes, { initialEntries: ["/spectra?case_id=CASE-001"] });
    render(<Providers><RouterProvider router={router} /></Providers>);
    await waitFor(() => expect(useInvestigation.getState().caseId).toBe("CASE-001"));
    await screen.findByRole("table", { name: "Roles in ring SYN-C1 by snapshot" });
  }

  beforeEach(() => {
    useInvestigation.getState().reset();
    usePlayback.getState().reset();
  });
  afterEach(cleanup);

  it("makes the unknown role visible and selectable", async () => {
    await open();
    await waitFor(() => expect(row("Unknown").textContent).toBe("?UnknownUnavailable11"));
    const unknown = legend().getByRole("button", { name: "Select role Unknown" });
    fireEvent.click(unknown);
    expect(useInvestigation.getState().selection).toEqual({ kind: "role", id: "unknown" });
    expect(unknown.getAttribute("aria-pressed")).toBe("true");
    expect(await screen.findByText("Showing the role Unknown: A.")).toBeTruthy();
    expect(await inspector().findByRole("button", { name: "Account A · confidence 0.20" })).toBeTruthy();
    expect(inspector().getByText(/Unknown is a role the model supplied/)).toBeTruthy();

    fireEvent.click(inspector().getByRole("button", { name: "Account A · confidence 0.20" }));
    expect(useInvestigation.getState().selection).toEqual({ kind: "account", id: "A" });
  });

  it("shows only the snapshots the replay has reached, and Unavailable where no roles were supplied", async () => {
    await open();
    fireEvent.click(screen.getByRole("button", { name: /^S2 / }));
    await waitFor(() => expect(legend().getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Role", "S1", "S2"]));
    await waitFor(() => expect(row("Distributor").textContent).toBe("◆DistributorUnavailable1"));
    expect(row("No role supplied").textContent).toBe("—No role suppliedUnavailable0");
    fireEvent.click(legend().getByRole("button", { name: "Select role Unknown" }));
    expect(await inspector().findByRole("button", { name: "Account A · confidence 0.15" })).toBeTruthy();
  });
});
