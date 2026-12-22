/**
 * Picks and lines up intelligence/fingerprint vectors for display. Nothing here
 * scores, ranks or compares rings: the vectors are shown as supplied.
 */
import type { Fingerprint, Snapshot } from "@/api/generated/contracts";
import { isReplaying, type PlaybackState } from "@/stores/playback";

/**
 * Ring colours, dataviz dark categorical slots 1-4, checked with the palette
 * validator against the workstation surface #0d1422 (lightness, chroma, CVD,
 * contrast all pass). Each colour goes with a direct label and the legend.
 */
export const RING_PALETTE = ["#338ced", "#e76624", "#00a888", "#d28e05"] as const;
export const MAX_COMPARED = RING_PALETTE.length;

/**
 * Labels for a vector's positions. No approved feature names exist in any
 * contract yet (awaiting Mayur, H-014), so every position is "unlabelled".
 */
export function featureLabels(length: number): string[] {
  return Array.from({ length }, (_, i) => `feature ${i + 1} (unlabelled)`);
}

/**
 * The newest fingerprint per ring whose snapshot the replay has reached. While
 * replaying, a snapshot with an unknown time is skipped rather than guessed, and
 * an unknown cursor reaches nothing.
 */
export function fingerprintsAt(all: Fingerprint[], snapshots: Snapshot[], playback: Pick<PlaybackState, "status" | "asOf">): Fingerprint[] {
  const replaying = isReplaying(playback);
  if (replaying && !playback.asOf) return [];
  const times = new Map(snapshots.map((s) => [s.snapshot_id, s.as_of]));
  const cutoff = replaying ? Date.parse(playback.asOf!) : Infinity;
  const byRing = new Map<string, { fp: Fingerprint; at: number | null }[]>();
  for (const fp of all) {
    const iso = times.get(fp.snapshot_id);
    const at = iso ? Date.parse(iso) : null;
    if (replaying && (at === null || at > cutoff)) continue;
    byRing.set(fp.ring_id, [...(byRing.get(fp.ring_id) ?? []), { fp, at }]);
  }
  const out: Fingerprint[] = [];
  for (const list of byRing.values()) {
    const known = list.filter((x) => x.at !== null).sort((a, b) => b.at! - a.at!);
    // Several records with no known time: which is newest is unknown, so none is picked.
    const pick = known[0] ?? (list.length === 1 ? list[0] : undefined);
    if (pick) out.push(pick.fp);
  }
  return out.sort((a, b) => a.ring_id.localeCompare(b.ring_id));
}

/** Why a fingerprint cannot sit on the same bars as the reference, or null when it can. */
export function notComparable(ref: Fingerprint, fp: Fingerprint): string | null {
  if (fp.descriptor_version !== ref.descriptor_version) return `descriptor ${fp.descriptor_version}, not ${ref.descriptor_version}`;
  if (fp.vector.length !== ref.vector.length) return `${fp.vector.length} features, not ${ref.vector.length}`;
  return null;
}

/**
 * Gives a newly picked ring the lowest free colour slot. Colours follow the
 * ring, so unpicking one never repaints the rest. Null when all slots are taken.
 */
export function assignSlot(slots: Record<string, number>, ringId: string): Record<string, number> | null {
  if (ringId in slots) return slots;
  const used = new Set(Object.values(slots));
  const free = RING_PALETTE.findIndex((_, i) => !used.has(i));
  return free < 0 ? null : { ...slots, [ringId]: free };
}

/** The axis domain, always including zero so bars start from it even when values are negative. */
export function zeroDomain(values: number[]): [number, number] {
  const finite = values.filter(Number.isFinite);
  const lo = Math.min(0, ...finite);
  const hi = Math.max(0, ...finite);
  return lo === hi ? [0, 1] : [lo, hi];
}
