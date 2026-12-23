/**
 * GENERATED SYNTHETIC CANDIDATE-RING FIXTURE, for the ring views only. Not real
 * data, not engine or model output. Every record follows contracts/schemas/v1,
 * and the same records come out on every run.
 *
 * 250 accounts (SYN-0001 to SYN-0250): four candidate rings of 52, 58, 62 and
 * 72 accounts, and six accounts in no ring. Two accounts (SYN-0052, SYN-0172)
 * are also listed in a second ring from S3, so the "several rings" style shows.
 * The rings start at different times and grow with the replay; a ring record
 * lists only accounts that had a transfer by its snapshot.
 *
 * Load it with VITE_FIXTURE=synthetic-clusters (see docs/DEMO.md). The demo
 * fixture stays the default.
 */
import type { CandidateRing, Scenario, Snapshot, Transaction } from "@/api/generated/contracts";

const V = "1.0.0" as const;
const START = Date.UTC(2026, 0, 1, 9);
const MIN = 60_000;
const CHANNELS = ["UPI", "IMPS", "NEFT", "RTGS"];
const iso = (ms: number) => new Date(ms).toISOString().replace(".000Z", "Z");

export const CLUSTERS_FIXTURE = "synthetic-clusters";
const dataset_id = "synthetic-clusters-250";

/** mulberry32: small seeded random generator, so runs are repeatable. */
function seeded(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const id = (n: number) => `SYN-${String(n).padStart(4, "0")}`;

/** Ring layout of the fixture: who is in it, when it starts and which snapshots list it. */
const RINGS = [
  { ring_id: "SYN-G1", first: 1, size: 52, startMin: 0, snapshots: ["S1", "S2", "S3"] },
  { ring_id: "SYN-G2", first: 53, size: 58, startMin: 10, snapshots: ["S1", "S2", "S3"] },
  { ring_id: "SYN-G3", first: 111, size: 62, startMin: 45, snapshots: ["S2", "S3"] },
  { ring_id: "SYN-G4", first: 173, size: 72, startMin: 75, snapshots: ["S3"] },
] as const;
const OUTSIDE = [245, 246, 247, 248, 249, 250];
/** Account → the other ring it is also listed in, from S3. */
const SECOND_RING: Record<string, string> = { [id(52)]: "SYN-G2", [id(172)]: "SYN-G4" };

export interface ClustersFixture {
  scenario: Scenario;
  snapshots: Snapshot[];
  transactions: Transaction[];
  candidateRings: CandidateRing[];
}

let cached: ClustersFixture | null = null;

export function syntheticClusters(): ClustersFixture {
  if (cached) return cached;
  const random = seeded(250);
  const pick = (n: number) => Math.floor(random() * n);
  const draft: Omit<Transaction, "transaction_id">[] = [];
  const add = (from: number, to: number, at: number) =>
    draft.push({
      schema_version: V,
      source_account_id: id(from),
      destination_account_id: id(to),
      amount_minor: 1_000 + pick(5_000_000),
      currency: "INR",
      timestamp: iso(START + Math.round(at / 1000) * 1000),
      channel: CHANNELS[pick(CHANNELS.length)],
      dataset_id,
    });

  // Inside each ring: the first account is the hub, the next eight lead sub-groups.
  const subs = (r: (typeof RINGS)[number]) => Array.from({ length: 8 }, (_, i) => r.first + 1 + i);
  for (const r of RINGS) {
    const start = r.startMin * MIN;
    const lead = subs(r);
    for (let i = 1; i < r.size; i++) {
      const acct = r.first + i;
      const firstAt = start + (i / r.size) * 35 * MIN + pick(60_000);
      const target = i <= 8 || random() < 0.35 ? r.first : lead[pick(i < 9 ? 1 : 8)]!;
      add(acct, target === acct ? r.first : target, firstAt);
      // A second transfer inside the ring, later.
      const later = firstAt + (5 + pick(60)) * MIN;
      if (later < 119 * MIN) add(acct, random() < 0.5 ? r.first : lead[pick(8)]!, later);
    }
  }
  // Between rings: lead accounts of two different rings, once both have started.
  for (let i = 0; i < 34; i++) {
    const a = pick(4);
    const b = (a + 1 + pick(3)) % 4;
    const ra = RINGS[a]!, rb = RINGS[b]!;
    const from = random() < 0.35 ? ra.first : subs(ra)[pick(8)]!;
    const to = random() < 0.35 ? rb.first : subs(rb)[pick(8)]!;
    add(from, to, Math.min((Math.max(ra.startMin, rb.startMin) + 38 + pick(40)) * MIN, 118 * MIN + pick(60_000)));
  }
  // Accounts in no ring: two transfers each with a lead account of one ring.
  OUTSIDE.forEach((acct, i) => {
    const r = RINGS[i % 4]!;
    add(acct, subs(r)[i]!, (r.startMin + 20 + i * 4) * MIN);
    add(subs(r)[(i + 3) % 8]!, acct, (r.startMin + 30 + i * 4) * MIN);
  });
  // The bridge accounts also send to their second ring, before S3.
  add(52, RINGS[1].first, 100 * MIN);
  add(172, RINGS[3].first, 105 * MIN);

  draft.sort((a, b) => a.timestamp.localeCompare(b.timestamp) || a.source_account_id.localeCompare(b.source_account_id));
  const transactions: Transaction[] = draft.map((t, i) => ({ ...t, transaction_id: `SYN-TX-${String(i + 1).padStart(6, "0")}` }));

  const snapshots: Snapshot[] = [
    { schema_version: V, snapshot_id: "S1", graph_id: "G-synthetic-clusters", as_of: iso(START + 40 * MIN) },
    { schema_version: V, snapshot_id: "S2", graph_id: "G-synthetic-clusters", as_of: iso(START + 80 * MIN) },
    { schema_version: V, snapshot_id: "S3", graph_id: "G-synthetic-clusters", as_of: iso(START + 120 * MIN) },
  ];
  const firstSeen = new Map<string, string>();
  for (const t of transactions)
    for (const a of [t.source_account_id, t.destination_account_id]) if (!firstSeen.has(a)) firstSeen.set(a, t.timestamp);

  const candidateRings: CandidateRing[] = [];
  for (const s of snapshots)
    for (const r of RINGS) {
      if (!(r.snapshots as readonly string[]).includes(s.snapshot_id)) continue;
      const members = Array.from({ length: r.size }, (_, i) => id(r.first + i));
      if (s.snapshot_id === "S3") members.push(...Object.keys(SECOND_RING).filter((a) => SECOND_RING[a] === r.ring_id));
      candidateRings.push({
        schema_version: V,
        ring_id: r.ring_id,
        snapshot_id: s.snapshot_id,
        account_ids: members.filter((a) => (firstSeen.get(a) ?? "~") <= s.as_of),
        // Placeholder: the contract requires a score. Nothing scored these rings, and the ring views never read it.
        score: 0.5,
      });
    }

  cached = {
    scenario: { schema_version: V, scenario_id: "SCN-rings-250", dataset_id, synthetic: true },
    snapshots,
    transactions,
    candidateRings,
  };
  return cached;
}
