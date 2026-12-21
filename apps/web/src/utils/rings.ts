/** Picks the ring record to show. A ring has one ml/candidate-ring record per snapshot it was found in. */
import type { CandidateRing, Snapshot } from "@/api/generated/contracts";
import type { PlaybackState } from "@/stores/playback";

/** No replay running: the latest record applies. */
export const LATEST: Pick<PlaybackState, "status" | "asOf"> = { status: "idle", asOf: null };

/**
 * The latest record, for any of these rings, whose snapshot the replay has
 * reached. Undefined when there is none, or when the snapshot's time is unknown
 * and a choice would be a guess.
 */
export function ringAsOf(
  ringIds: string[],
  rings: CandidateRing[],
  snapshots: Snapshot[],
  { status, asOf }: Pick<PlaybackState, "status" | "asOf">,
): CandidateRing | undefined {
  const own = rings.filter((r) => ringIds.includes(r.ring_id));
  const replaying = asOf !== null || status !== "idle"; // started, even if no event has arrived yet
  if (!replaying && own.length === 1) return own[0];
  const times = new Map(snapshots.map((s) => [s.snapshot_id, s.as_of]));
  let latest: { ring: CandidateRing; at: string } | undefined;
  for (const ring of own) {
    const at = times.get(ring.snapshot_id);
    if (!at || (replaying && (!asOf || at > asOf))) continue;
    if (!latest || at > latest.at) latest = { ring, at };
  }
  return latest?.ring;
}
