/**
 * What we actually know about the event stream. The replay contract has no
 * connection status yet (apps/web/HANDOFFS.md, H-002), so this never claims
 * "connected" merely because the data source is live.
 */
import { useSourceMode } from "@/api/client";
import type { SourceMode } from "@/api/source";
import { usePlayback, type PlaybackStatus } from "@/stores/playback";

export type StreamState = "fixture" | "idle" | "streaming" | "reconnecting" | "stale" | "disconnected";

export function streamState(mode: SourceMode, status: PlaybackStatus): StreamState {
  if (status === "error") return "disconnected";
  if (status === "reconnecting" || status === "buffering") return "reconnecting";
  if (status === "stale") return "stale";
  if (mode === "fixture") return "fixture";
  return status === "playing" ? "streaming" : "idle";
}

export const streamLabel: Record<StreamState, string> = {
  fixture: "offline (fixture)",
  idle: "not streaming",
  streaming: "streaming",
  reconnecting: "reconnecting",
  stale: "stale (no data)",
  disconnected: "disconnected",
};

export const useStreamState = () => streamState(useSourceMode(), usePlayback((s) => s.status));
