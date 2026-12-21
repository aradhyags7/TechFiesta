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
  | { kind: "ring"; id: string };

/** Which visual encoding is active. The legend must describe exactly this. */
export type EncodingMode = "risk" | "role" | "flow";

export interface Filters {
  roles: AccountRoleKind[] | null; // null = all
  minAmountMinor: number | null;
  edgeKinds: ("observed" | "allocated")[];
}

export interface InvestigationState {
  caseId: string | null;
  ringId: string | null;
  snapshotId: string | null;
  runId: string | null;
  scenarioId: string | null;
  selection: Selection;
  hovered: Selection;
  mode: EncodingMode;
  filters: Filters;
  inspectorOpen: boolean;

  /**
   * Replaces the whole case context. Anything not supplied becomes null, so a
   * new case never inherits the previous case's run or snapshot.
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
  select: (s: Selection) => void;
  hover: (s: Selection) => void;
  setMode: (m: EncodingMode) => void;
  setFilters: (f: Partial<Filters>) => void;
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
  filters: { roles: null, minAmountMinor: null, edgeKinds: ["observed", "allocated"] } as Filters,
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
    })),
  setSnapshot: (snapshotId) => set({ snapshotId }),
  setRun: (runId) => set({ runId }),
  setScenario: (scenarioId) => set({ scenarioId }),
  // Clearing the selection leaves the inspector as it is.
  select: (selection) => set((s) => ({ selection, inspectorOpen: selection.kind !== "none" ? true : s.inspectorOpen })),
  hover: (hovered) => set({ hovered }),
  setMode: (mode) => set({ mode }),
  setFilters: (f) => set((s) => ({ filters: { ...s.filters, ...f } })),
  setInspectorOpen: (inspectorOpen) => set({ inspectorOpen }),
  reset: () => set(initial),
}));

export const isSelected = (sel: Selection, kind: Selection["kind"], id: string) =>
  sel.kind === kind && "id" in sel && sel.id === id;
