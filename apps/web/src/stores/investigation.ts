/**
 * THE shared investigation state (Zustand). One selection for every view.
 *
 * Holds IDs and interaction state only — never server payloads (those live in
 * TanStack Query) and never renderer state (that lives in refs).
 */
import { create } from "zustand";
import type { AccountRoleKind } from "@/api/generated/contracts";

export type Selection =
  | { kind: "none" }
  | { kind: "account"; id: string }
  | { kind: "transaction"; id: string }
  | { kind: "case"; id: string }
  | { kind: "evidence"; id: string }
  | { kind: "allocation"; id: string }
  | { kind: "ring"; id: string }
  /** The accounts with this supplied role in the ring and snapshot shown. "none": accounts with no role record. */
  | { kind: "role"; id: AccountRoleKind | "none" };

/** Which visual encoding is active. The legend must describe exactly this. */
export type EncodingMode = "risk" | "role" | "flow" | "cluster";

/** What the case graph and its table show. Display only. null means no limit. */
export interface Filters {
  /** "none" stands for accounts with no role supplied. */
  roles: (AccountRoleKind | "none")[] | null;
  /** Limits on the supplied score, inclusive. */
  minRisk: number | null;
  maxRisk: number | null;
  /** Whether to show accounts that have no score. Never treated as a score of 0. */
  unscored: boolean;
  /** Event time, UTC, inclusive. */
  from: string | null;
  to: string | null;
  /** Limits on the observed amount, inclusive, in minor units of `currency`. */
  minAmountMinor: number | null;
  maxAmountMinor: number | null;
  currency: string | null;
  /** "allocated" = has an AFCE attributed amount in the active run, "observed" = has none. */
  edgeKinds: ("observed" | "allocated")[];
}

export const NO_FILTERS: Filters = {
  roles: null,
  minRisk: null,
  maxRisk: null,
  unscored: true,
  from: null,
  to: null,
  minAmountMinor: null,
  maxAmountMinor: null,
  currency: null,
  edgeKinds: ["observed", "allocated"],
};

export interface InvestigationState {
  caseId: string | null;
  ringId: string | null;
  snapshotId: string | null;
  runId: string | null;
  /** Prism: the counterfactual scenario shown next to the baseline. Cleared when another case opens. */
  scenarioId: string | null;
  selection: Selection;
  hovered: Selection;
  mode: EncodingMode;
  filters: Filters;
  /** Accounts the user expanded (true) or collapsed (false) in the case graph. The rest follow the default. */
  expansion: Record<string, boolean>;
  inspectorOpen: boolean;

  /**
   * Replaces the whole case context. Anything not supplied becomes null, so a
   * new case never inherits the previous case's run or snapshot. Filters,
   * expanded accounts and the Prism scenario also start fresh, unless the same
   * case is opened again.
   */
  openCase: (c: {
    caseId: string;
    ringId: string | null;
    runId?: string | null;
    snapshotId?: string | null;
    /** false leaves the inspector as it is (used when restoring a deep link). */
    openInspector?: boolean;
  }) => void;
  setSnapshot: (snapshotId: string | null) => void;
  setRun: (runId: string | null) => void;
  setScenario: (scenarioId: string | null) => void;
  /** Opens the inspector for anything but "none", unless `open` is false. */
  select: (s: Selection, opts?: { open?: boolean }) => void;
  hover: (s: Selection) => void;
  setMode: (m: EncodingMode) => void;
  setFilters: (f: Partial<Filters>) => void;
  setExpanded: (accountId: string, expanded: boolean) => void;
  setInspectorOpen: (open: boolean) => void;
  /** Explicit reset. Route changes must NOT call this. */
  reset: () => void;
}

const initial = {
  caseId: null,
  ringId: null,
  snapshotId: null,
  runId: null,
  scenarioId: null,
  selection: { kind: "none" } as Selection,
  hovered: { kind: "none" } as Selection,
  mode: "risk" as EncodingMode,
  filters: NO_FILTERS,
  expansion: {} as Record<string, boolean>,
  inspectorOpen: true,
};

export const useInvestigation = create<InvestigationState>()((set) => ({
  ...initial,
  openCase: ({ caseId, ringId, runId = null, snapshotId = null, openInspector = true }) =>
    set((s) => ({
      caseId,
      ringId,
      runId,
      snapshotId,
      selection: { kind: "case", id: caseId },
      inspectorOpen: openInspector ? true : s.inspectorOpen,
      ...(caseId === s.caseId ? {} : { filters: NO_FILTERS, expansion: {}, scenarioId: null }),
    })),
  setSnapshot: (snapshotId) => set({ snapshotId }),
  setRun: (runId) => set({ runId }),
  setScenario: (scenarioId) => set({ scenarioId }),
  // Clearing the selection leaves the inspector as it is.
  select: (selection, { open = true } = {}) =>
    set((s) => {
      const inspectorOpen = open && selection.kind !== "none" ? true : s.inspectorOpen;
      // The same item again changes nothing, so nothing re-renders or redraws. On a graph, the
      // first click of a double click on a selected account then leaves the second one on time.
      if (sameSelection(s.selection, selection) && inspectorOpen === s.inspectorOpen) return s;
      return { selection, inspectorOpen };
    }),
  hover: (hovered) => set({ hovered }),
  setMode: (mode) => set({ mode }),
  setFilters: (f) => set((s) => ({ filters: { ...s.filters, ...f } })),
  setExpanded: (id, expanded) => set((s) => ({ expansion: { ...s.expansion, [id]: expanded } })),
  setInspectorOpen: (inspectorOpen) => set({ inspectorOpen }),
  reset: () => set(initial),
}));

export const isSelected = (sel: Selection, kind: Selection["kind"], id: string) =>
  sel.kind === kind && "id" in sel && sel.id === id;

const sameSelection = (a: Selection, b: Selection) =>
  a.kind === b.kind && ("id" in a ? "id" in b && a.id === b.id : true);
