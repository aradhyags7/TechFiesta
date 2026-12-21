/**
 * Replay/playback state. The `generation` counter is the guard against stale
 * events: every seek/reset starts a new generation, and any event tagged with an
 * older generation is dropped (contracts/events/README.md: "A seek starts a
 * fresh stream generation. Do not apply stale events to a newer snapshot.").
 */
import { create } from "zustand";
import type { EventEnvelope, Transaction } from "@/api/generated/contracts";

export type PlaybackStatus = "idle" | "playing" | "paused" | "buffering" | "reconnecting" | "ended" | "error";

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

  play: () => void;
  pause: () => void;
  setSpeed: (speed: number) => void;
  /** Starts a new generation and clears derived display state. Returns it. */
  seek: (asOf: string | null) => number;
  reset: () => number;
  /** Returns false when the event was rejected (stale generation, duplicate). */
  apply: (generation: number, event: EventEnvelope<Transaction>) => boolean;
  setStatus: (status: PlaybackStatus) => void;
}

export const usePlayback = create<PlaybackState>()((set, get) => ({
  status: "idle",
  generation: 0,
  speed: 1,
  asOf: null,
  seen: new Set(),
  events: [],
  bufferLimit: 500,

  play: () => set({ status: "playing" }),
  pause: () => set({ status: "paused" }),
  setSpeed: (speed) => set({ speed }),
  seek: (asOf) => {
    const generation = get().generation + 1;
    set({ generation, asOf, seen: new Set(), events: [], status: "paused" });
    return generation;
  },
  reset: () => {
    const generation = get().generation + 1;
    set({ generation, asOf: null, seen: new Set(), events: [], status: "idle" });
    return generation;
  },
  apply: (generation, event) => {
    const s = get();
    if (generation !== s.generation) return false; // stale stream generation
    if (s.seen.has(event.event_id)) return false; // duplicate
    const seen = new Set(s.seen).add(event.event_id);
    // Dropping from the DISPLAY buffer never discards the canonical record (that is in the query cache / backend).
    const events = [...s.events, event].slice(-s.bufferLimit);
    const asOf = s.asOf && s.asOf > event.occurred_at ? s.asOf : event.occurred_at;
    set({ seen, events, asOf });
    return true;
  },
  setStatus: (status) => set({ status }),
}));
