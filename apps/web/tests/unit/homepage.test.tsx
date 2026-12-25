/** The homepage (/): the fixture reads, the layout rules and the scroll mapping behind the homepage. */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { riskScores, transactions } from "@/mocks/fixtures/syntheticDemo";
import { accountById, accounts, observed, transfers, tracedOutsideRing } from "@/features/homepage/data";
import { NOTES, PLAN, hillLevels } from "@/features/homepage/content";
import { backgroundSite } from "@/features/homepage/scene/background";
import { blackFrame, coreRiseAt, ease, finite, frameDelta, keyAt, nightAt, sceneProgress } from "@/features/homepage/scene/motion";
import { AccountCard } from "@/features/homepage/sections/AccountCard";

describe("homepage data, read from the synthetic demo fixture", () => {
  it("has the 16 named accounts and 17 transfers, with nothing added", () => {
    expect(accounts).toHaveLength(16);
    expect(transfers.map((t) => t.id)).toEqual(transactions.map((t) => t.transaction_id));
    expect(transfers.find((t) => t.id === "TX-0003")!.rupees).toBe(500_000);
  });

  it("uses the supplied scores as of 11:00, and none where none is supplied", () => {
    const at11 = (id: string) => riskScores.find((r) => r.account_id === id && r.as_of === "2026-01-01T11:00:00Z")!.score;
    for (const id of ["B", "C", "D", "E", "F", "M", "Y1", "Y2", "Y3"]) expect(accountById[id]!.score).toBe(at11(id));
    for (const id of ["A", "X1", "X6"]) expect(accountById[id]!.score).toBeNull();
  });

  it("colours copper only the traced transfers into the candidate ring", () => {
    expect(transfers.filter((t) => t.tracedIntoRing).map((t) => t.id)).toEqual(["TX-0003", "TX-0005", "TX-0006", "TX-0011", "TX-0012", "TX-0015"]);
    expect(tracedOutsideRing("M").map((t) => t.id)).toEqual(["TX-0008"]);
  });

  it("keeps M out of the ring: a potential bystander with a sage core", () => {
    const m = accountById.M!;
    expect(m.ringId).toBeNull();
    expect(m.role).toBe("bystander");
    expect(m.kind).toBe("sage");
    expect(accountById.B!.ringId).toBe("SYN-C1");
  });

  it("puts every scored account in one of the legend's classes", () => {
    for (const a of accounts) if (a.score !== null && a.kind !== "sage") expect(a.score).toBeGreaterThanOrEqual(0.5);
  });

  it("places every named account, and only those", () => {
    expect(Object.keys(PLAN).sort()).toEqual(accounts.map((a) => a.id).sort());
  });

  it("gives the hills 8, 6 and 3 levels from the money moved inside them", () => {
    expect([hillLevels("c1"), hillLevels("c2"), hillLevels("x")]).toEqual([8, 6, 3]);
  });

  it("quotes figures that match the fixture", () => {
    expect(NOTES[2]!.map((n) => n[1])).toEqual(["B: four bands", "E: ₹9,31,000\nin three bands", "M: ₹17,000"]);
    expect(observed("E", "out")).toBe(460_000);
  });
});

describe("seeded background", () => {
  const named = Object.values(PLAN).map(([x, z]) => ({ x, z }));
  it("is the same on every visit and never links to a named account", () => {
    const a = backgroundSite(named), b = backgroundSite(named);
    expect(a).toEqual(b);
    expect(a.nodes).toHaveLength(72);
    const ids = new Set(a.nodes.map((n) => n.id));
    for (const l of a.links) expect(ids.has(l.from) && ids.has(l.to)).toBe(true);
  });
});

describe("scroll to scene", () => {
  const m = { scrollY: 0, vh: 900, chaptersTop: 900, chapterHeight: 1215, endTop: 5000 };
  it("maps the hero to 0–1, the chapters to 1–4 and Break ground to 5", () => {
    expect(sceneProgress(m)).toBe(0);
    expect(sceneProgress({ ...m, scrollY: 900 })).toBe(1);
    expect(sceneProgress({ ...m, scrollY: 900 + 1215 * 2 })).toBe(3);
    expect(sceneProgress({ ...m, scrollY: 900 + 1215 * 9 })).toBe(4);
    expect(sceneProgress({ ...m, endTop: 400 })).toBe(5);
  });
  it("turns to night between 2.2 and 2.8 and back to day for Break ground", () => {
    expect(nightAt(2.2)).toBe(0);
    expect(nightAt(2.8)).toBe(1);
    expect(nightAt(4)).toBe(1);
    expect(nightAt(5)).toBe(0);
  });
  it("raises the cores between the first two chapters and holds at each stop", () => {
    expect(coreRiseAt(1)).toBeCloseTo(0.1);
    expect(coreRiseAt(2)).toBe(1);
    expect(keyAt(2.05)).toEqual(keyAt(2));
  });
});

describe("account card", () => {
  it("says M was traced but is not in the ring", () => {
    render(<AccountCard id="M" onBack={() => {}} />);
    expect(screen.getByText("Not in the candidate ring. Potential bystander, review required")).toBeTruthy();
    expect(screen.getByText("TX-0008 (B to M, ₹2,000) was also traced. Exposure is not involvement.")).toBeTruthy();
    expect(screen.queryByText(/^In candidate ring/)).toBeNull();
  });
  it("shows Unavailable for a missing score and names the suspected ring", () => {
    const { unmount } = render(<AccountCard id="A" onBack={() => {}} />);
    expect(screen.getByText("Unavailable")).toBeTruthy();
    unmount();
    render(<AccountCard id="B" onBack={() => {}} />);
    expect(screen.getByText("In candidate ring SYN-C1 (suspected), CASE-001")).toBeTruthy();
    expect(screen.getByText("0.91")).toBeTruthy();
  });
});

describe("frame timing", () => {
  it("never gives a negative or huge step, so the easing cannot turn NaN", () => {
    expect(frameDelta(1000, 0)).toBe(16); // first frame
    expect(frameDelta(1016, 1000)).toBe(16);
    expect(frameDelta(90_000, 1000)).toBe(250); // a long pause
    expect(frameDelta(5, 60_000)).toBe(16); // a clock that restarted
    const ease = 1 - Math.exp(-frameDelta(5, 60_000) / 220);
    expect(Number.isFinite(ease) && ease > 0 && ease < 1).toBe(true);
    expect(keyAt(5).every(Number.isFinite)).toBe(true); // the "Break ground" camera
  });

  it("keeps every scene value finite whatever bad number reaches it", () => {
    for (const bad of [Number.NaN, Infinity, -Infinity]) {
      expect(finite(bad, 3)).toBe(3);
      expect(keyAt(bad).every(Number.isFinite)).toBe(true);
      expect(Number.isFinite(nightAt(bad))).toBe(true);
      expect(Number.isFinite(coreRiseAt(bad))).toBe(true);
      const e = ease(bad, 220);
      expect(e >= 0 && e <= 1).toBe(true);
    }
    expect(finite(0.4, 3)).toBe(0.4);
    expect(ease(-50, 220)).toBe(0); // never eases backwards
    expect(ease(16, 220)).toBeCloseTo(1 - Math.exp(-16 / 220));
    // A page whose chapters have no height yet: 0 / 0 must not reach the camera.
    expect(sceneProgress({ scrollY: 900, vh: 800, chaptersTop: 900, chapterHeight: 0, endTop: 5000 })).toBe(1);
  });

  it("tells an empty black frame from the darkest real one", () => {
    expect(blackFrame([0, 0, 0, 255, 1, 2, 0, 255, 0, 0, 0, 255])).toBe(true);
    expect(blackFrame([0x1f, 0x24, 0x1f, 255, 0, 0, 0, 255, 0, 0, 0, 255])).toBe(false); // night sky in one corner
    expect(blackFrame([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0])).toBe(false); // transparent: the still image shows through
    expect(blackFrame([])).toBe(false);
  });
});
