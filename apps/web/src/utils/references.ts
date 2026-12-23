/**
 * Resolve referenced IDs against loaded records. A dangling reference is a
 * visible incomplete state — never silently dropped or fabricated.
 */
export interface Resolution<T> {
  resolved: T[];
  missing: string[];
}

export function resolveRefs<T>(ids: string[], records: T[] | undefined, idOf: (r: T) => string): Resolution<T> {
  const byId = new Map((records ?? []).map((r) => [idOf(r), r] as const));
  const resolved: T[] = [];
  const missing: string[] = [];
  for (const id of ids) {
    const r = byId.get(id);
    if (r) resolved.push(r);
    else missing.push(id);
  }
  return { resolved, missing };
}
