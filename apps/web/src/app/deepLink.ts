/**
 * Deep-link format: the path is the view and `case_id` is the only parameter,
 * e.g. /explorer?case_id=CASE-001. Case IDs are opaque. Do not add account IDs,
 * names or any other personal data here: URLs end up in history and logs.
 */
export const CASE_PARAM = "case_id";

export function readCaseId(params: URLSearchParams): string | null {
  return params.get(CASE_PARAM)?.trim() || null;
}

/** Built from scratch, so unknown parameters are never carried along. */
export function caseSearch(caseId: string | null): string {
  return caseId ? `?${new URLSearchParams({ [CASE_PARAM]: caseId })}` : "";
}

/** Router state for "the user opened this case", as opposed to a restored link. */
export interface OpenCaseState {
  openInspector?: boolean;
}
