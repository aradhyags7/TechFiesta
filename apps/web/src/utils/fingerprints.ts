/**
 * Picks and lines up intelligence/fingerprint vectors for display. Nothing here
 * scores, ranks or compares rings: the vectors are shown as supplied.
 */
import type { BackendDescriptor, BackendFingerprint } from "@/api/backendContracts";
import type { Fingerprint, Snapshot } from "@/api/generated/contracts";
import { isReplaying, type PlaybackState } from "@/stores/playback";
import { SERIES_SLOTS } from "@/styles/tokens";

/** One colour slot per compared ring: the theme's series palette (useTokens().seriesPalette). Each goes with a direct label and the legend. */
export const MAX_COMPARED = SERIES_SLOTS;

/** Labels for a vector sent without descriptors: every position is "unlabelled", never guessed. */
export function featureLabels(length: number): string[] {
  return Array.from({ length }, (_, i) => `feature ${i + 1} (unlabelled)`);
}

/** Vector positions that share a unit, so they can share an axis. */
export interface FeatureGroup {
  /** null: no descriptors, so no unit is known. */
  unit: string | null;
  positions: number[];
  labels: string[];
}

const sameNames = (a: BackendDescriptor[], b: BackendDescriptor[]) => a.length === b.length && a.every((d, i) => d.name === b[i]!.name && d.unit === b[i]!.unit);

/**
 * The supplied descriptors for the drawn fingerprints, or null when they cannot
 * name every position: none sent, a count that differs from the vector, or
 * fingerprints that disagree.
 */
export function suppliedDescriptors(drawn: BackendFingerprint[]): BackendDescriptor[] | null {
  const first = drawn[0]?.descriptors;
  if (!first || first.length !== drawn[0]!.vector.length) return null;
  return drawn.every((f) => f.descriptors && sameNames(first, f.descriptors)) ? first : null;
}

/** One group per unit, in the order the units first appear; a single unlabelled group without descriptors. */
export function featureGroups(length: number, descriptors: BackendDescriptor[] | null): FeatureGroup[] {
  if (!descriptors) return [{ unit: null, positions: Array.from({ length }, (_, i) => i), labels: featureLabels(length) }];
  const groups = new Map<string, FeatureGroup>();
  descriptors.forEach((d, i) => {
    const g = groups.get(d.unit) ?? { unit: d.unit, positions: [], labels: [] };
    g.positions.push(i);
    g.labels.push(d.name.replaceAll("_", " "));
    groups.set(d.unit, g);
  });
  return [...groups.values()];
}

/**
 * The newest fingerprint per ring whose snapshot the replay has reached. While
 * replaying, a snapshot with an unknown time is skipped rather than guessed, and
 * an unknown cursor reaches nothing.
 */
export function fingerprintsAt<F extends Fingerprint>(all: F[], snapshots: Snapshot[], playback: Pick<PlaybackState, "status" | "asOf">): F[] {
  const replaying = isReplaying(playback);
  if (replaying && !playback.asOf) return [];
  const times = new Map(snapshots.map((s) => [s.snapshot_id, s.as_of]));
  const cutoff = replaying ? Date.parse(playback.asOf!) : Infinity;
  const byRing = new Map<string, { fp: F; at: number | null }[]>();
  for (const fp of all) {
    const iso = times.get(fp.snapshot_id);
    const at = iso ? Date.parse(iso) : null;
    if (replaying && (at === null || at > cutoff)) continue;
    byRing.set(fp.ring_id, [...(byRing.get(fp.ring_id) ?? []), { fp, at }]);
  }
  const out: F[] = [];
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
  const free = Array.from({ length: MAX_COMPARED }, (_, i) => i).findIndex((i) => !used.has(i));
  return free < 0 ? null : { ...slots, [ringId]: free };
}

/** The axis domain, always including zero so bars start from it even when values are negative. */
export function zeroDomain(values: number[]): [number, number] {
  const finite = values.filter(Number.isFinite);
  const lo = Math.min(0, ...finite);
  const hi = Math.max(0, ...finite);
  return lo === hi ? [0, 1] : [lo, hi];
}
