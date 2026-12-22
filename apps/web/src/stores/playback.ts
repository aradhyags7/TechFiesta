/**
 * Replay/playback state. The `generation` counter is the guard against stale
 * events: every seek/reset starts a new generation, and any event tagged with an
 * older generation is dropped (contracts/events/README.md: "A seek starts a
 * fresh stream generation. Do not apply stale events to a newer snapshot.").
 */
import { create } from "zustand";
import type { EventEnvelope, Transaction } from "@/api/generated/contracts";

/**
 * "reconnecting": the live stream dropped and is being retried. "stale": the live
 * stream is open but nothing, not even a heartbeat, came for a while, so what is
 * shown may be out of date. "error": the stream stopped and will not retry
 * (see `streamProblem`).
 */
export type PlaybackStatus = "idle" | "playing" | "paused" | "buffering" | "reconnecting" | "stale" | "ended" | "error";

/** Why the live stream stopped, as the server or the client said it. */
export interface StreamProblem {
  /** HTTP status, or null when there was none (no generation set, unreachable). */
  status: number | null;
  code: string | null;
  message: string;
}

/** Live events not applied, by reason. Display-only counts. */
export interface DroppedEvents {
  /** The envelope or its payload is outside the contract. */
  outsideContract: number;
  /** Earlier than an event already applied for the same run. */
  outOfOrder: number;
}

const NO_DROPS: DroppedEvents = { outsideContract: 0, outOfOrder: 0 };

/** Seconds of arrival history kept for the event-rate chart. */
export const ARRIVAL_WINDOW_S = 60;

export interface ArrivalBucket {
  /** Wall-clock second (Unix time) in which this browser applied the events. */
  second: number;
  count: number;
}

export interface PlaybackState {
  status: PlaybackStatus;
  generation: number;
  speed: number;
  /** Current event-time cursor (UTC ISO). */
  asOf: string | null;
  /** Applied event IDs for dedupe within the current generation. */
  seen: Set<string>;
  /** Bounded display buffer of applied transaction events, newest last. */
  events: EventEnvelope<Transaction>[];
  bufferLimit: number;
  /** Applied events per wall-clock second. Display-only, and separate from the bounded buffer. */
  arrivals: ArrivalBucket[];
  /** Live only: the last event ID received in this generation, sent as Last-Event-ID to resume. */
  streamCursor: string | null;
  streamProblem: StreamProblem | null;
  dropped: DroppedEvents;

  play: () => void;
  pause: () => void;
  setSpeed: (speed: number) => void;
  /** Starts a new generation and clears derived display state. Returns it. */
  seek: (asOf: string | null) => number;
  reset: () => number;
  /** Returns false when the event was rejected (stale generation, duplicate). */
  apply: (generation: number, event: EventEnvelope<Transaction>) => boolean;
  /**
   * Moves the cursor forward with no event, for the time after the last one.
   * Returns false for an older generation or a time that is not later.
   */
  advanceClock: (generation: number, asOf: string) => boolean;
  setStatus: (status: PlaybackStatus) => void;
  /**
   * Live only: an event with no transaction to show (its payload has no schema
   * yet). Dedupes it and moves the cursor to its time. False when rejected.
   */
  note: (generation: number, eventId: string, occurredAt: string) => boolean;
  /** Live only. Each ignores an older generation. */
  setStreamCursor: (generation: number, eventId: string) => void;
  failStream: (generation: number, problem: StreamProblem) => void;
  countDropped: (generation: number, reason: keyof DroppedEvents) => void;
  /**
   * The server cannot resume from the cursor: start a new generation from the
   * beginning of the stream and keep playing. Returns it.
   */
  restartStream: () => number;
}

/** Pause applies: the replay is moving, loading a seek, or (live) recovering its stream. */
export const showsPause = (status: PlaybackStatus) =>
  status === "playing" || status === "buffering" || status === "reconnecting" || status === "stale";

/** A replay has started, even if no event has arrived yet. Records from after its cursor must not be shown. */
export const isReplaying = ({ status, asOf }: Pick<PlaybackState, "status" | "asOf">) => asOf !== null || status !== "idle";

const freshStream = { streamCursor: null, streamProblem: null, dropped: NO_DROPS };

export const usePlayback = create<PlaybackState>()((set, get) => ({
  status: "idle",
  generation: 0,
  speed: 1,
  asOf: null,
  seen: new Set(),
  events: [],
  bufferLimit: 500,
  arrivals: [],
  streamCursor: null,
  streamProblem: null,
  dropped: NO_DROPS,

  play: () => set({ status: "playing", streamProblem: null }),
  pause: () => set({ status: "paused" }),
  setSpeed: (speed) => set({ speed }),
  seek: (asOf) => {
    const generation = get().generation + 1;
    set({ generation, asOf, seen: new Set(), events: [], arrivals: [], status: "paused", ...freshStream });
    return generation;
  },
  reset: () => {
    const generation = get().generation + 1;
    set({ generation, asOf: null, seen: new Set(), events: [], arrivals: [], status: "idle", ...freshStream });
    return generation;
  },
  restartStream: () => {
    const generation = get().generation + 1;
    set({ generation, asOf: null, seen: new Set(), events: [], arrivals: [], status: "playing", ...freshStream });
    return generation;
  },
  apply: (generation, event) => {
    const s = get();
    if (generation !== s.generation) return false; // stale stream generation
    if (s.seen.has(event.event_id)) return false; // duplicate
    s.seen.add(event.event_id); // in place: copying it per event is quadratic over a long replay
    // Dropping from the DISPLAY buffer never discards the canonical record (that is in the query cache / backend).
    const events = [...s.events, event].slice(-s.bufferLimit);
    const asOf = s.asOf && s.asOf > event.occurred_at ? s.asOf : event.occurred_at;
    const second = Math.floor(Date.now() / 1000);
    const last = s.arrivals.at(-1);
    const arrivals =
      last?.second === second
        ? [...s.arrivals.slice(0, -1), { second, count: last.count + 1 }]
        : [...s.arrivals.filter((a) => a.second > second - ARRIVAL_WINDOW_S), { second, count: 1 }];
    set({ events, asOf, arrivals });
    return true;
  },
  advanceClock: (generation, asOf) => {
    const s = get();
    if (generation !== s.generation) return false;
    if (s.asOf && Date.parse(asOf) <= Date.parse(s.asOf)) return false;
    set({ asOf });
    return true;
  },
  setStatus: (status) => set({ status }),
  note: (generation, eventId, occurredAt) => {
    const s = get();
    if (generation !== s.generation || s.seen.has(eventId)) return false;
    s.seen.add(eventId);
    if (!s.asOf || Date.parse(occurredAt) > Date.parse(s.asOf)) set({ asOf: occurredAt });
    return true;
  },
  setStreamCursor: (generation, streamCursor) => {
    if (generation === get().generation) set({ streamCursor });
  },
  failStream: (generation, streamProblem) => {
    if (generation === get().generation) set({ status: "error", streamProblem });
  },
  countDropped: (generation, reason) => {
    const s = get();
    if (generation === s.generation) set({ dropped: { ...s.dropped, [reason]: s.dropped[reason] + 1 } });
  },
}));
