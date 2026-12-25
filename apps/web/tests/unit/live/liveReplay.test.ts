import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createLiveReplay } from "@/visualization/simulation/liveReplay";
import { usePlayback } from "@/stores/playback";
import * as B from "./backendShapes";

interface Conn {
  url: URL;
  headers: Record<string, string>;
  push: (s: string) => void;
  close: () => void;
}
let conns: Conn[];
let respond: (url: URL, headers: Record<string, string>) => Response | "stream";

beforeEach(() => {
  conns = [];
  respond = () => "stream";
  usePlayback.getState().reset();
  usePlayback.getState().play();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string, init: RequestInit) => {
      const url = new URL(input, "http://localhost");
      const headers = init.headers as Record<string, string>;
      const r = respond(url, headers);
      if (r !== "stream") return r;
      let ctrl!: ReadableStreamDefaultController<Uint8Array>;
      const body = new ReadableStream<Uint8Array>({ start: (c) => void (ctrl = c) });
      // As a real fetch does: aborting errors the body being read.
      init.signal?.addEventListener("abort", () => {
        try {
          ctrl.error(new DOMException("aborted", "AbortError"));
        } catch {
          /* already closed */
        }
      });
      const enc = new TextEncoder();
      conns.push({ url, headers, push: (s) => ctrl.enqueue(enc.encode(s)), close: () => ctrl.close() });
      return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream; charset=utf-8" } });
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

const fast = { staleMs: 200, backoffMs: [20] };
const tx = (id: string, at: string, extra: Partial<Parameters<typeof B.sseFrame>[0]> = {}) =>
  B.sseFrame({ event_id: id, occurred_at: at, payload: B.txPayload(`T-${id}`, at), ...extra });

describe("live replay driver", () => {
  it("discovers the latest server generation when none is configured", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: string, init?: RequestInit) => {
        if (String(input).includes("/events/generations")) {
          return new Response(
            JSON.stringify({ schema_version: "1.0.0", items: [{ generation: 1 }, { generation: 4 }, { generation: 2 }] }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Promise<Response>((resolve) => {
          const url = new URL(input, "http://localhost");
          const headers = Object.fromEntries(new Headers(init?.headers).entries());
          let controller!: ReadableStreamDefaultController<Uint8Array>;
          const body = new ReadableStream<Uint8Array>({ start: (c) => (controller = c) });
          const encoder = new TextEncoder();
          const c = { url, headers, signal: init?.signal ?? undefined, send: (s: string) => controller.enqueue(encoder.encode(s)), push: (s: string) => controller.enqueue(encoder.encode(s)), close: () => controller.close(), drop: (e: unknown) => controller.error(e) };
          conns.push(c);
          resolve(new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } }));
        });
      }),
    );
    const d = createLiveReplay({ serverGeneration: null, ...fast });
    d.start();
    await vi.waitFor(() => expect(conns).toHaveLength(1));
    expect(conns[0]!.url.searchParams.get("generation")).toBe("4");
    d.stop();
  });

  it("fails gracefully when /events/generations returns an empty list", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ schema_version: "1.0.0", items: [] }), { status: 200, headers: { "Content-Type": "application/json" } })),
    );
    createLiveReplay({ serverGeneration: null, ...fast }).start();
    await vi.waitFor(() => expect(usePlayback.getState().status).toBe("error"));
    expect(usePlayback.getState().streamProblem?.message).toBe("No server generations available to replay.");
  });

  it("fails gracefully when /events/generations fails with a network error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
    createLiveReplay({ serverGeneration: null, ...fast }).start();
    await vi.waitFor(() => expect(usePlayback.getState().status).toBe("error"));
    expect(usePlayback.getState().streamProblem?.message).toContain("/api/v1/events/generations");
  });

  it("applies contract transactions once, in the server's order, and drops the rest", async () => {
    const onEvent = vi.fn();
    const d = createLiveReplay({ serverGeneration: 3, onEvent, ...fast });
    d.start();
    await vi.waitFor(() => expect(conns).toHaveLength(1));
    const c = conns[0]!;
    expect(c.url.pathname).toBe("/api/v1/events");
    expect(c.url.searchParams.get("generation")).toBe("3");
    expect(c.headers["Last-Event-ID"]).toBeUndefined();

    c.push(": keepalive\n\n");
    c.push(tx("e1", "2026-01-01T10:00:00Z", { generation: 3 }));
    c.push(tx("e1", "2026-01-01T10:00:00Z", { generation: 3 })); // duplicate
    c.push(tx("e2", "2026-01-01T10:01:00Z", { generation: 2 })); // another server generation
    c.push(B.sseFrame({ event_id: "e3", generation: 3, occurred_at: "2026-01-01T10:02:00Z", payload: { amount_minor: 5 } })); // outside the contract
    // Source order is the order to apply (contracts/events/README.md), even when occurred_at goes back.
    c.push(tx("e4", "2026-01-01T09:59:00Z", { generation: 3 }));
    c.push(tx("e5", "2026-01-01T09:58:00Z", { generation: 3, run_id: "SYN-RUN2" }));
    c.push(B.sseFrame({ event_id: "e6", event_type: "investigations.created", generation: 3, occurred_at: "2026-01-01T10:03:00Z", payload: { case_id: "SYN-C1" } }));
    await vi.waitFor(() => expect(usePlayback.getState().streamCursor).toBe("e6"));

    const s = usePlayback.getState();
    expect(s.events.map((e) => e.event_id)).toEqual(["e1", "e4", "e5"]);
    expect(s.events[0]).toMatchObject({ subject: "transactions.ingested", run_id: "SYN-RUN1", payload: { transaction_id: "T-e1" } });
    expect(s.dropped).toEqual({ outsideContract: 1 });
    expect(s.asOf).toBe("2026-01-01T10:03:00Z");
    expect(onEvent).toHaveBeenCalledWith("investigations.created", "SYN-RUN1", { case_id: "SYN-C1" });
    d.stop();
  });

  it("resumes from Last-Event-ID after the stream drops, and reports the reconnect", async () => {
    const onReconnected = vi.fn();
    const d = createLiveReplay({ serverGeneration: 1, onReconnected, ...fast });
    d.start();
    await vi.waitFor(() => expect(conns).toHaveLength(1));
    // The first connection is not a reconnect.
    expect(onReconnected).not.toHaveBeenCalled();
    conns[0]!.push(tx("e1", "2026-01-01T10:00:00Z"));
    await vi.waitFor(() => expect(usePlayback.getState().streamCursor).toBe("e1"));
    const statuses: string[] = [];
    const unsub = usePlayback.subscribe((st, prev) => st.status !== prev.status && statuses.push(st.status));
    conns[0]!.close();
    await vi.waitFor(() => expect(conns).toHaveLength(2));
    expect(statuses).toContain("reconnecting");
    expect(conns[1]!.headers["Last-Event-ID"]).toBe("e1");
    await vi.waitFor(() => expect(onReconnected).toHaveBeenCalledTimes(1));
    conns[1]!.push(tx("e2", "2026-01-01T10:01:00Z"));
    await vi.waitFor(() => expect(usePlayback.getState().events.map((e) => e.event_id)).toEqual(["e1", "e2"]));
    expect(usePlayback.getState().status).toBe("playing");
    unsub();
    d.stop();
  });

  it("starts a new generation and reloads when the server cannot resume", async () => {
    usePlayback.getState().setStreamCursor(usePlayback.getState().generation, "gone");
    respond = (_u, h) =>
      h["Last-Event-ID"] === "gone" ? B.json(B.apiError("invalid_request", "Unknown Last-Event-ID 'gone' for generation 1"), 400) : "stream";
    const onReplaced = vi.fn();
    const before = usePlayback.getState().generation;
    createLiveReplay({ serverGeneration: 1, onReplaced, ...fast }).start();
    await vi.waitFor(() => expect(onReplaced).toHaveBeenCalledOnce());
    const s = usePlayback.getState();
    expect(s.generation).toBe(before + 1);
    expect(s.streamCursor).toBeNull();
    expect(s.status).toBe("playing");
  });

  it("stops on a 401 and shows the server's error, without retrying", async () => {
    respond = () => B.json(B.apiError("unauthorized", "Missing x-test-reviewer-id header"), 401);
    createLiveReplay({ serverGeneration: 1, ...fast }).start();
    await vi.waitFor(() => expect(usePlayback.getState().status).toBe("error"));
    expect(usePlayback.getState().streamProblem).toEqual({
      status: 401,
      code: "unauthorized",
      message: "HTTP 401 · unauthorized · Missing x-test-reviewer-id header (error body missing request_id)",
    });
    await new Promise((r) => setTimeout(r, 60));
    expect(fetch).toHaveBeenCalledOnce();
  });

  it("marks a silent stream stale, then reopens it", async () => {
    const d = createLiveReplay({ serverGeneration: 1, staleMs: 40, backoffMs: [10] });
    d.start();
    await vi.waitFor(() => expect(usePlayback.getState().status).toBe("stale"));
    await vi.waitFor(() => expect(conns.length).toBeGreaterThanOrEqual(2));
    conns.at(-1)!.push(": keepalive\n\n");
    await vi.waitFor(() => expect(usePlayback.getState().status).toBe("playing"));
    d.stop();
  });

  it("drops what arrives after a seek started a new generation", async () => {
    const d = createLiveReplay({ serverGeneration: 1, ...fast });
    d.start();
    await vi.waitFor(() => expect(conns).toHaveLength(1));
    usePlayback.getState().seek(null);
    conns[0]!.push(tx("late", "2026-01-01T10:00:00Z"));
    await new Promise((r) => setTimeout(r, 30));
    expect(usePlayback.getState().events).toEqual([]);
    expect(usePlayback.getState().streamCursor).toBeNull();
    d.stop();
  });
});
