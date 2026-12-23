/**
 * Live replay driver: reads GET /api/v1/events (SSE) with the same start/stop
 * contract as fixtureReplay.ts. Route, query and headers are as the backend
 * implements them (origin/backend f315b10; H-018).
 *
 * - Generation: the server's is read from VITE_STRATUM_REPLAY_GENERATION, because
 *   no route lists or creates one yet. Unset: the stream is Unavailable.
 * - Dedupe by event_id (the store's `seen`). Per-run order is the order the
 *   server sends: contracts/events/README.md says replay "emits events in
 *   source order per run", and a resume continues after the cursor, so events
 *   are applied as they arrive and never re-sorted by occurred_at.
 * - Stale events: frames from another server generation, or arriving after the
 *   client generation changed (seek, reset), are dropped.
 * - Reconnect: resume with Last-Event-ID from the store's cursor, backing off,
 *   and report the stream open again (`onReconnected`). If the server cannot
 *   resume from it, start a new generation from the beginning of the stream and
 *   replace the loaded records (`onReplaced`).
 * - A stream that is open but silent past `staleMs` is marked stale; past twice
 *   that it is dropped and reopened.
 */
import type { EventEnvelope, Transaction } from "@/api/generated/contracts";
import { apiUrl, problemFrom } from "@/api/http";
import { checkAs } from "@/api/liveChecks";
import { readSse, type SseFrame } from "@/api/sse";
import { usePlayback } from "@/stores/playback";
import type { ReplayDriver } from "./fixtureReplay";

export const BACKOFF_MS = [1000, 2000, 4000, 8000, 16000, 30000];
export const STALE_MS = 10_000;

export const NO_GENERATION =
  "Unavailable: no server generation to replay. Set VITE_STRATUM_REPLAY_GENERATION in apps/web/.env.local; no route lists generations yet (awaiting Shrikar, H-018).";

export interface LiveReplayOptions {
  serverGeneration: number | null;
  /** The server could not resume, and the stream restarted: reload what is shown. */
  onReplaced?: () => void;
  /** The stream is open again after a dropped, failed or stale connection. Not called on the first one. */
  onReconnected?: () => void;
  /** An event that is not a transaction arrived (no payload schema yet), e.g. to refresh cases. */
  onEvent?: (eventType: string) => void;
  staleMs?: number;
  backoffMs?: number[];
}

const isUnknownCursor = (code: string | null, message: string | null) =>
  code === "unknown_last_event_id" || /unknown last-event-id/i.test(message ?? "");

export function createLiveReplay(opts: LiveReplayOptions): ReplayDriver {
  const staleMs = opts.staleMs ?? STALE_MS;
  const backoff = opts.backoffMs ?? BACKOFF_MS;
  let ctrl: AbortController | null = null;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;
  let staleTimer: ReturnType<typeof setTimeout> | null = null;
  let deadTimer: ReturnType<typeof setTimeout> | null = null;
  let running = false;
  let attempt = 0;
  /** Bumped per connection, so a dropped one cannot schedule a second retry. */
  let conn = 0;

  const clearTimers = () => {
    for (const t of [retryTimer, staleTimer, deadTimer]) if (t) clearTimeout(t);
    retryTimer = staleTimer = deadTimer = null;
  };
  const stop = () => {
    running = false;
    conn++;
    clearTimers();
    ctrl?.abort();
    ctrl = null;
  };
  const current = (gen: number) => running && usePlayback.getState().generation === gen;

  const retry = (gen: number, mine: number) => {
    if (!current(gen) || mine !== conn) return;
    conn++;
    clearTimers();
    ctrl?.abort();
    usePlayback.getState().setStatus("reconnecting");
    const wait = backoff[Math.min(attempt, backoff.length - 1)];
    attempt++;
    retryTimer = setTimeout(() => void connect(gen), wait);
  };

  const heard = (gen: number, mine: number) => {
    if (staleTimer) clearTimeout(staleTimer);
    if (deadTimer) clearTimeout(deadTimer);
    const s = usePlayback.getState();
    if (s.status === "stale" || s.status === "reconnecting") s.setStatus("playing");
    staleTimer = setTimeout(() => current(gen) && usePlayback.getState().setStatus("stale"), staleMs);
    deadTimer = setTimeout(() => retry(gen, mine), staleMs * 2);
  };

  const handle = (gen: number, frame: SseFrame) => {
    if (frame.kind === "comment") return; // heartbeat
    const store = usePlayback.getState();
    if (frame.id) store.setStreamCursor(gen, frame.id);
    let raw: unknown;
    try {
      raw = JSON.parse(frame.data);
    } catch {
      return store.countDropped(gen, "outsideContract");
    }
    const env = checkAs("envelope", raw);
    if (!env.ok || (frame.id !== null && frame.id !== env.value.event_id) || frame.event !== env.value.event_type) {
      return store.countDropped(gen, "outsideContract");
    }
    const e = env.value;
    if (resolvedGeneration === null || e.generation !== resolvedGeneration) return; // another server generation: stale
    if (store.seen.has(e.event_id)) return;

    if (e.event_type === "transactions.ingested") {
      const tx = checkAs("transaction", e.payload);
      if (!tx.ok) return store.countDropped(gen, "outsideContract");
      // Our envelope names the channel `subject`; the backend calls it `event_type`.
      const ours: EventEnvelope<Transaction> = {
        event_id: e.event_id,
        schema_version: e.schema_version,
        subject: e.event_type,
        occurred_at: e.occurred_at,
        run_id: e.run_id,
        payload: tx.value,
      };
      store.apply(gen, ours);
    } else if (store.note(gen, e.event_id, e.occurred_at)) {
      opts.onEvent?.(e.event_type);
    }
  };

  let resolvedGeneration: number | null = opts.serverGeneration;

  async function discoverGeneration(gen: number, mine: number): Promise<number | null> {
    let res: Response;
    try {
      res = await fetch(apiUrl("/events/generations"), { signal: ctrl?.signal, cache: "no-store" });
    } catch {
      if (current(gen) && mine === conn) {
        usePlayback.getState().failStream(gen, { status: null, code: null, message: "Could not reach /api/v1/events/generations to discover replay generation." });
      }
      return null;
    }
    if (!current(gen) || mine !== conn) return null;
    if (!res.ok) {
      const p = await problemFrom(res);
      if (current(gen) && mine === conn) {
        usePlayback.getState().failStream(gen, { status: res.status, code: p.code, message: p.message });
      }
      return null;
    }
    let body: unknown;
    try {
      body = await res.json();
    } catch {
      if (current(gen) && mine === conn) {
        usePlayback.getState().failStream(gen, { status: res.status, code: null, message: "Malformed JSON from /api/v1/events/generations." });
      }
      return null;
    }
    if (!current(gen) || mine !== conn) return null;
    const items = (body as { items?: unknown } | null)?.items;
    if (!Array.isArray(items) || items.length === 0) {
      usePlayback.getState().failStream(gen, { status: null, code: null, message: "No server generations available to replay." });
      return null;
    }
    const valid = items
      .map((item) => (item as { generation?: unknown } | null)?.generation)
      .filter((g): g is number => typeof g === "number" && Number.isSafeInteger(g) && g >= 1);
    if (valid.length === 0) {
      usePlayback.getState().failStream(gen, { status: null, code: null, message: "Malformed generation entries returned by /api/v1/events/generations." });
      return null;
    }
    return Math.max(...valid);
  }

  async function connect(gen: number) {
    if (!current(gen)) return;
    const mine = ++conn;
    const store = usePlayback.getState();
    ctrl = new AbortController();
    if (resolvedGeneration === null) {
      const discovered = await discoverGeneration(gen, mine);
      if (discovered === null || !current(gen) || mine !== conn) return;
      resolvedGeneration = discovered;
    }
    const headers: Record<string, string> = { Accept: "text/event-stream" };
    if (store.streamCursor) headers["Last-Event-ID"] = store.streamCursor;
    let res: Response;
    try {
      res = await fetch(apiUrl("/events", { generation: String(resolvedGeneration) }), { headers, signal: ctrl.signal, cache: "no-store" });
    } catch {
      return retry(gen, mine);
    }
    if (!current(gen) || mine !== conn) return;
    if (!res.ok) {
      const p = await problemFrom(res);
      if (!current(gen) || mine !== conn) return;
      if (res.status === 400 && isUnknownCursor(p.code, p.serverMessage)) {
        usePlayback.getState().restartStream();
        opts.onReplaced?.();
        return;
      }
      if (res.status >= 500) return retry(gen, mine);
      return usePlayback.getState().failStream(gen, { status: res.status, code: p.code, message: p.message });
    }
    const type = res.headers.get("content-type") ?? "";
    if (!type.includes("text/event-stream") || !res.body) {
      return usePlayback.getState().failStream(gen, { status: res.status, code: null, message: `The events route answered ${type || "with no content type"}, not an event stream.` });
    }
    const recovered = attempt > 0;
    attempt = 0;
    heard(gen, mine);
    if (recovered) opts.onReconnected?.();
    try {
      for await (const frame of readSse(res.body)) {
        if (!current(gen) || mine !== conn) return;
        heard(gen, mine);
        handle(gen, frame);
      }
    } catch {
        // Dropped connection, or aborted by stop() or retry(): retry() checks which.
    }
    retry(gen, mine);
  }

  const start = () => {
    stop();
    running = true;
    attempt = 0;
    resolvedGeneration = opts.serverGeneration;
    const s = usePlayback.getState();
    void connect(s.generation);
  };

  return { start, stop };
}
