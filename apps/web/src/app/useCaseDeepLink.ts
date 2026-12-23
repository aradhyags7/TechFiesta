/**
 * Keeps `?case_id=` and the investigation store in step.
 *
 * - The URL changed (first load, back/forward, a link): restore that case.
 * - The store changed, or a view change dropped the parameter: rewrite the URL.
 *
 * To open a case from a view, navigate to it with caseSearch(). Do not call
 * openCase() and navigate() together: the two updates can race.
 */
import { useEffect, useRef, useState } from "react";
import { useLocation, useSearchParams } from "react-router";
import { getSource, useSourceMode } from "@/api/client";
import { useCaseContext } from "@/api/queries/caseContext";
import { useInvestigation } from "@/stores/investigation";
import { caseSearch, readCaseId, type OpenCaseState } from "./deepLink";

export type DeepLinkStatus = "idle" | "opening" | "not-found" | "error";

export function useCaseDeepLink() {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const urlId = readCaseId(params);
  const source = useSourceMode();
  const previousSource = useRef(source);
  const caseId = useInvestigation((s) => s.caseId);
  const openCase = useInvestigation((s) => s.openCase);
  const [requested, setRequested] = useState<string | null>(null);
  const seen = useRef<{ url: string | null; store: string | null }>({ url: null, store: null });

  useEffect(() => {
    const storeChanged = seen.current.store !== caseId;
    const urlChanged = seen.current.url !== urlId;
    seen.current = { url: urlId, store: caseId };

    const enteringLive = previousSource.current !== source && source === "live";
    previousSource.current = source;
    if (enteringLive && urlId) {
      setRequested(urlId);
    } else if (storeChanged || (!urlId && caseId)) {
      setRequested(null);
      if (urlId !== caseId) setParams(caseSearch(caseId), { replace: true });
    } else if (urlChanged) {
      setRequested(urlId !== caseId ? urlId : null);
    }
    // setParams changes identity on every navigation; only the two IDs matter.
  }, [urlId, caseId, source]);

  const context = useCaseContext(requested);
  const openInspector = (location.state as OpenCaseState | null)?.openInspector ?? false;
  useEffect(() => {
    if (requested && context.data) {
      openCase({ ...context.data, openInspector });
      setRequested(null);
    }
  }, [requested, context.data, openCase, openInspector]);

  const status: DeepLinkStatus = !requested
    ? "idle"
    : context.isError
      ? "error"
      : context.data === null
        ? "not-found"
        : "opening";

  return {
    status,
    requestedId: requested,
    /** Case ID that view links should carry. A case that failed to open is not carried. */
    linkCaseId: status === "opening" ? requested : caseId,
    /** Why the case failed to open, when it did. */
    error: context.error,
    retry: () => {
      getSource().refresh?.();
      void context.refetch();
    },
    /** Drops the failed link and goes back to the open case, if there is one. */
    dismiss: () => setParams(caseSearch(caseId), { replace: true }),
  };
}
