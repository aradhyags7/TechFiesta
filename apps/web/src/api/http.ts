/**
 * Fetch helpers for the live API. The browser only ever talks to its own origin:
 * the Vite dev proxy forwards /api to the backend (vite.config.ts) and adds the
 * test reviewer header there, so no credential reaches the bundle.
 */
import { check, describeProblems } from "./liveChecks";

export const API_BASE = "/api/v1";

/**
 * The API does not serve this, or answered outside the contract. Views show
 * "Unavailable" with the reason and never substitute fixture data.
 */
export class Unavailable extends Error {
  readonly kind = "unavailable";
  /**
   * True when asking again can change the answer because the source keeps it
   * (live: /snapshots, until refresh()). Then the view offers Try again; a
   * route that is not served, or a field outside the contract, does not.
   */
  readonly retryable: boolean;
  constructor(
    readonly what: string,
    readonly reason: string,
    opts: { retryable?: boolean } = {},
  ) {
    super(`${what}: ${reason}`);
    this.name = "Unavailable";
    this.retryable = opts.retryable ?? false;
  }
}

export const notServed = (what: string) => new Unavailable(what, "not served by the API yet (awaiting Shrikar, H-018)");

/** Contract-check failure: names the fields, fills nothing in. */
export const outsideContract = (what: string, problems: { missing: string[]; invalid: string[] }, count?: { bad: number; total: number }) =>
  new Unavailable(
    what,
    `${count && count.total > 1 ? `${count.bad} of ${count.total} records ` : "the response "}${describeProblems(problems)} (outside the v1 contract, H-018)`,
  );

/** The API answered with an error, or could not be reached. */
export class ApiProblem extends Error {
  readonly kind = "api";
  constructor(
    /** HTTP status; null when the request never got an answer. */
    readonly status: number | null,
    /** The server's error code and message, as sent. Null when the body had none. */
    readonly code: string | null,
    readonly serverMessage: string | null,
    readonly requestId: string | null,
    /** Why the error body is outside common/error, if it is. */
    readonly bodyProblem: string | null,
  ) {
    super(
      status === null
        ? "The API could not be reached through the dev proxy."
        : [`HTTP ${status}`, code, serverMessage].filter(Boolean).join(" · ") + (bodyProblem ? ` (error body ${bodyProblem})` : ""),
    );
    this.name = "ApiProblem";
  }
}

export const isUnavailable = (e: unknown): e is Unavailable => e instanceof Unavailable;
export const isApiProblem = (e: unknown): e is ApiProblem => e instanceof ApiProblem;

const errorSpec = { required: { schema_version: "version", code: "id", message: "id", request_id: "id" } } as const;

export async function problemFrom(res: Response): Promise<ApiProblem> {
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    return new ApiProblem(res.status, null, null, null, "missing or not JSON");
  }
  const c = check<{ code: string; message: string; request_id: string }>(errorSpec, body);
  if (c.ok) return new ApiProblem(res.status, c.value.code, c.value.message, c.value.request_id, null);
  const b = (typeof body === "object" && body) as Record<string, unknown>;
  const str = (v: unknown) => (typeof v === "string" && v ? v : null);
  return new ApiProblem(res.status, str(b && b.code), str(b && b.message), null, describeProblems(c));
}

export interface RequestOptions {
  query?: Record<string, string | undefined>;
  method?: "GET" | "POST";
  body?: unknown;
  signal?: AbortSignal;
  /** Statuses that resolve to null instead of throwing (e.g. 404 for "no such record"). */
  allow?: number[];
}

export function apiUrl(path: string, query?: Record<string, string | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined) q.set(k, v);
  const qs = q.toString();
  return `${API_BASE}${path}${qs ? `?${qs}` : ""}`;
}

export async function requestJson(path: string, opts: RequestOptions = {}): Promise<unknown> {
  let res: Response;
  try {
    res = await fetch(apiUrl(path, opts.query), {
      method: opts.method ?? "GET",
      headers: { Accept: "application/json", ...(opts.body !== undefined && { "Content-Type": "application/json" }) },
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      signal: opts.signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiProblem(null, null, null, null, null);
  }
  if (opts.allow?.includes(res.status)) return null;
  if (!res.ok) throw await problemFrom(res);
  try {
    return await res.json();
  } catch {
    throw new Unavailable(path, "the response was not JSON");
  }
}

/**
 * Items of a common/paginated-response. `items` must be an array and
 * `next_cursor` a string or null; anything else is outside the contract.
 */
export function pageItems(what: string, raw: unknown): { items: unknown[]; next: string | null } {
  const r = (typeof raw === "object" && raw) as Record<string, unknown>;
  const missing: string[] = [];
  const invalid: string[] = [];
  if (!r || r.schema_version === undefined) missing.push("schema_version");
  else if (r.schema_version !== "1.0.0") invalid.push("schema_version");
  if (!r || r.items === undefined) missing.push("items");
  else if (!Array.isArray(r.items)) invalid.push("items");
  if (!r || !("next_cursor" in r)) missing.push("next_cursor");
  else if (r.next_cursor !== null && (typeof r.next_cursor !== "string" || !r.next_cursor)) invalid.push("next_cursor");
  if (missing.length || invalid.length) throw outsideContract(what, { missing, invalid });
  return { items: r.items as unknown[], next: (r.next_cursor as string | null) ?? null };
}
