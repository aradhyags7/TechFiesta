/**
 * Copy and layout for the "Survey" homepage. Copy and layout come from the approved
 * design (direction C). Figures quoted in the copy are read from ./data, so they
 * cannot drift from the fixture.
 */
import { accountById, inr, observed, transfers, transfersOf } from "./data";

/* ---- Layout. Placement only: not a supplied result. ---- */

/** A hill in the site model. Its placement is layout for this demo. */
export type HillId = "c1" | "c2" | "x";
export const HILL_LABEL: Record<HillId, string> = { c1: "Case 001", c2: "Case 002", x: "Everyday payments" };

/** Account → [plan x, plan z, hill]. The hill an account stands on is layout, chosen for the picture. */
export const PLAN: Record<string, [number, number, HillId]> = {
  A: [-2.5, 0.9, "c1"], B: [-1.2, 0.3, "c1"], C: [0, 1.25, "c1"], D: [0.1, -0.9, "c1"], E: [1.35, 0.2, "c1"], F: [2.65, -0.3, "c1"], M: [-0.95, -1.7, "c1"],
  Y1: [4.1, -3.3, "c2"], Y2: [5, -2.4, "c2"], Y3: [4.2, -1.5, "c2"],
  X1: [-4.6, -1.2, "x"], X2: [-5.3, -2.2, "x"], X3: [-4.1, -2.6, "x"], X4: [-6, -1.1, "x"], X5: [-5.3, -0.2, "x"], X6: [-3.5, -0.8, "x"],
};

/** Hill centre: [x, z, radius, squash]. Levels come from money moved inside (see hillLevels). */
export const HILL_SHAPE: Record<HillId, [number, number, number, number]> = {
  c1: [0.2, -0.1, 4.1, 0.66],
  c2: [4.5, -2.5, 2.2, 0.95],
  x: [-4.8, -1.4, 2.5, 0.85],
};

/**
 * Hill levels follow the log of the money moved inside the hill: round(2·log10(₹) − 5),
 * which gives 8, 6 and 3 here. A sum of observed amounts, for display only.
 */
export const movedInside = (hill: HillId) =>
  transfers.filter((t) => PLAN[t.from]?.[2] === hill && PLAN[t.to]?.[2] === hill).reduce((s, t) => s + t.rupees, 0);
export const hillLevels = (hill: HillId) => Math.max(1, Math.round(2 * Math.log10(Math.max(10, movedInside(hill))) - 5));

/** Illustrative background communities: [x, z] centres and their levels. Seeded, the same on every visit. */
export const BACKGROUND_GROUPS: [number, number][] = [[-4.5, 3.1], [0.3, 4.1], [4.7, 2.5], [-0.9, -4.5], [7.3, 0.3], [-7.6, 1.4]];
export const BACKGROUND_LEVELS = [3, 3, 4, 3, 3, 3];

/** Camera key per scroll stop: [azimuth, elevation, distance, target x, y, z, view offset x, y]. */
export type Key = [number, number, number, number, number, number, number, number];
export const KEYS: Key[] = [
  [0, 1.5, 27, 0.2, 0, 0.4, 0.16, 0.05],
  [0.12, 1.42, 20, 0.4, 0, 0.2, 0.17, 0],
  [0.5, 0.42, 18, 0.4, 1.2, 0, -0.17, 0],
  [-0.55, 0.5, 23, 0.4, 0.9, -0.3, 0.18, 0],
  [0.35, 0.62, 27, 0, 0.6, 0, -0.15, 0],
  [0.9, 0.2, 24, 0, 1.3, 0, 0.2, -0.04],
];
/** Camera when a hill is in focus: [azimuth, elevation, distance, target x, y, z]. */
export const FOCUS: Record<HillId, [number, number, number, number, number, number]> = {
  c1: [0.45, 0.42, 13, 0.2, 1.2, -0.1],
  c2: [0.5, 0.45, 10, 4.5, 0.8, -2.4],
  x: [0.3, 0.6, 10, -4.8, 0.5, -1.4],
};

/** Day → night colours: background, floor, faded stone, ground, thin arcs. */
export const DAY = ["#a7ab9b", "#9da191", "#a3a797", "#b9bbab", "#4d5249"];
export const NIGHT = ["#1f241f", "#2a302a", "#3a4139", "#565d53", "#a9ae9e"];

const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
const bands = (id: string) => { const n = transfersOf(id).length; return WORDS[n] ?? String(n); };
const through = (id: string) => observed(id, "in") + observed(id, "out");

/** Leader notes per scroll stop: [account, text, dx, dy]. */
export const NOTES: [string, string, number, number][][] = [
  [],
  [["B", "B", -60, -50], ["E", "E", 60, -60], ["M", "M", -60, -40], ["Y2", "Y2", 60, -40]],
  [["B", `B: ${bands("B")} bands`, -100, -60], ["E", `E: ${inr(through("E"))}\nin ${bands("E")} bands`, 90, -50], ["M", `M: ${inr(through("M"))}`, -90, 50]],
  [["E", "Case 001", 80, -90], ["Y2", "Case 002", 60, 70], ["M", "M: review required", -90, 60]],
  [],
  [],
];

/* ---- Copy ---- */

const tx = (id: string) => transfers.find((t) => t.id === id)!;
const toF = transfers.find((t) => PLAN[t.from]?.[2] === "c2" && t.to === "F")!;

export interface KeyItem { kind: "ivory" | "copper" | "bronze" | "sage" | "arc"; label: string }
export interface Chapter { title: string; body: string; more?: string; key?: KeyItem[] }

export const COPY = {
  h1: "STRATUM",
  tagline: "Read the ground",
  subtitle: "Financial network investigation",
  lead: "STRATUM surveys a transaction network like a piece of land. Busy communities rise as hills, and suspected accounts come up as core samples.",
  chapters: [
    {
      title: "Pins mark accounts",
      body: "From above, the network is a site plan. A hill gains contours as more money moves inside its community.",
      key: [
        { kind: "ivory", label: "Ivory pin: no score supplied" },
        { kind: "copper", label: "Copper core: supplied score of 0.75 or more" },
        { kind: "bronze", label: "Bronze core: supplied score of 0.50 to 0.75" },
        { kind: "sage", label: "Sage core: potential bystander, review required" },
        { kind: "arc", label: "Copper arc: traced transfers into the candidate ring" },
      ],
    },
    {
      title: "Drill where it matters",
      body: "As the view tilts, scored accounts rise out of the ground. Each band in a core is one transfer, and thicker bands carried more money.",
      more: `B holds ${bands("B")} bands: one large deposit, two equal halves out, and ${inr(tx("TX-0008").rupees)} to M.`,
    },
    {
      title: "Hills are communities",
      body: `Case 001 is the tallest hill because the most money moved inside it. Case 002 stands apart, joined by a single ${inr(toF.rupees)} transfer to F.`,
      more: "M stands on the same hill only because of where it is placed. It is not in the candidate ring: its short sage core marks a potential bystander, review required.",
    },
    {
      title: "Cross the site",
      body: "Select any core or pin to read its transfers, or travel to a community.",
    },
  ] satisfies Chapter[],
  dataNote:
    "Synthetic demo data. The 16 named accounts, 17 transfers, scores and roles come from the project's demo fixture, as of 11:00. Background accounts are seeded and illustrative. Where an account stands on the site is layout, not a supplied result.",
  inquiry: "The line of inquiry",
  instruments: "Field instruments",
  end: "Break ground",
  footer: ["STRATUM, Financial Network Intelligence and Investigation Engine", "TechFiesta, FT-04", "Synthetic demo data", "Cases are leads for human review"],
};

export const STEPS: [string, string, string][] = [
  ["Replay", "Transactions arrive in event order, just as they were recorded.", "Stratum Lab"],
  ["Find", "Graph learning proposes candidate rings and scores each account. A score ranks a lead. It is not a probability.", "Candidate rings"],
  ["Trace", "Flow reconstruction works out which incoming money funded which transfer.", "AFCE"],
  ["Assign", "Each account gets a suggested role, and people touched in passing are set apart.", "Spectra, Aegis"],
  ["Test", "Rewind to any moment, or take one account away and compare.", "Chronos, Prism"],
  ["Decide", "An investigator reviews the evidence and records the outcome. Nothing is frozen automatically.", "Report"],
];

export const INSTRUMENTS: [string, string][] = [
  ["AFCE", "Follows money through splits and merges, and keeps the amount it attributes separate from the amount observed."],
  ["Chronos", "Plays the network back through time, with the moment a ring likely began marked apart from when it was detected."],
  ["Spectra", "Suggests what each account does in a ring: distributor, pass-through, consolidator or exit. Unknown stays unknown."],
  ["Aegis", "Finds accounts that were only touched in passing, so that exposure is never mistaken for involvement."],
  ["Prism", "Asks what happens if an account is taken out. The original network is never altered."],
  ["Nexus", "Shows how rings connect, with recorded transfers drawn solid and resemblance drawn dashed."],
];

/** Every named account has a button in chapter 4, so keyboard users can select any of them. */
export const ACCOUNT_BUTTONS = Object.keys(PLAN).filter((id) => accountById[id]);
