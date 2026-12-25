import type { QueryClient } from "@tanstack/react-query";
import { fixtureSource, getSource, setSource } from "./client";
import { createHttpSource } from "./httpSource";
import { resolveCaseContext } from "./queries/caseContext";
import type { SourceMode } from "./source";
import { useInvestigation } from "@/stores/investigation";
import { usePlayback } from "@/stores/playback";

/**
 * Moves between the synthetic fixture and the live API. Nothing carries over:
 * the replay starts a new generation, the open case and selection are cleared,
 * and every cached query and mutation is removed, so no fixture record (or a
 * query key built from one, such as account IDs) can reach live mode, or the
 * other way round. Fixture is the default and the choice is not stored.
 *
 * Everything happens in one tick, so no render sees the new source next to old
 * records. Mounted views re-render on the source change and ask the new one.
 */
export function switchSource(mode: SourceMode, qc: QueryClient): void {
  if (getSource().mode === mode) return;
  const urlCaseId =
    typeof window !== "undefined"
      ? new URLSearchParams(window.location.search).get("case_id")?.trim() || null
      : null;
  void qc.cancelQueries();
  qc.clear();
  usePlayback.getState().reset();
  useInvestigation.getState().reset();
  setSource(mode === "live" ? createHttpSource() : fixtureSource);
  if (mode === "live" && urlCaseId) {
    useInvestigation.getState().openCase({ caseId: urlCaseId, ringId: null, openInspector: false });
    // The case stays in the URL at once; its ring, snapshot and run follow from the live
    // records. Without this the case was open with no ring, and the ring views said
    // "No case open". A case the API does not have, or cannot give, stays as it is: the
    // views say why.
    void resolveCaseContext(qc, urlCaseId).then(
      (ctx) => {
        if (ctx && getSource().mode === "live" && useInvestigation.getState().caseId === urlCaseId) {
          useInvestigation.getState().openCase({ ...ctx, openInspector: false });
        }
      },
      () => undefined,
    );
  }
}
