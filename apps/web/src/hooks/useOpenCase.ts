import { useCallback } from "react";
import { useNavigate } from "react-router";
import { caseSearch, type OpenCaseState } from "@/app/deepLink";
import { useInvestigation } from "@/stores/investigation";

/** Opens a case from any queue. The deep link does the opening (useCaseDeepLink); a case that is already open is just selected. */
export function useOpenCase() {
  const navigate = useNavigate();
  return useCallback(
    (caseId: string, pathname?: string) => {
      const { caseId: open, select } = useInvestigation.getState();
      if (open === caseId) {
        select({ kind: "case", id: caseId });
        if (!pathname) return;
      }
      const state: OpenCaseState = { openInspector: true };
      // Synchronous, not in a transition: otherwise the old view stays on screen while the
      // new view's code loads, and its links do not carry the case yet, so switching views
      // then would drop the case being opened. The new view shows "Loading view…" instead.
      void navigate({ pathname, search: caseSearch(caseId) }, { state, flushSync: true });
    },
    [navigate],
  );
}
