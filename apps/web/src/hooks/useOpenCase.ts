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
      void navigate({ pathname, search: caseSearch(caseId) }, { state });
    },
    [navigate],
  );
}
