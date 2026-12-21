/**
 * GENERATED SYNTHETIC NETWORK, for performance runs only. Not real data, not
 * engine or model output. The same size always produces the same records, and
 * every record follows contracts/schemas/v1.
 */
import type { RiskScore, Scenario, Snapshot, Transaction } from "@/api/generated/contracts";

const V = "1.0.0" as const;
const START = Date.UTC(2026, 0, 1, 8);
const CHANNELS = ["UPI", "IMPS", "NEFT", "RTGS"];
const iso = (ms: number) => new Date(ms).toISOString().replace(".000Z", "Z");

/** mulberry32: small seeded random generator, so runs are repeatable. */
function seeded(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export interface SyntheticNetwork {
  scenario: Scenario;
  snapshots: Snapshot[];
  transactions: Transaction[];
  riskScores: RiskScore[];
}

/** `accounts` accounts in groups of 50, with two transactions per account, one every 12 seconds. */
export function generateSyntheticNetwork(accounts: number): SyntheticNetwork {
  const random = seeded(accounts);
  const pick = (n: number) => Math.floor(random() * n);
  const dataset_id = `synthetic-generated-${accounts}`;
  const id = (i: number) => `SYN-${String(i).padStart(5, "0")}`;
  const GROUP = 50;

  const transactions = Array.from({ length: accounts * 2 }, (_, i): Transaction => {
    // The first pass gives every account a transfer; the second adds random ones.
    const source = i < accounts ? i : pick(accounts);
    const group = Math.floor(source / GROUP) * GROUP;
    const size = Math.min(GROUP, accounts - group);
    // 95% stay in the group and lean towards its first few accounts, which become hubs.
    let target = random() < 0.95 ? group + Math.floor(size * random() ** 3) : pick(accounts);
    if (target === source) target = (source + 1) % accounts;
    return {
      schema_version: V,
      transaction_id: `SYN-TX-${String(i + 1).padStart(6, "0")}`,
      source_account_id: id(source),
      destination_account_id: id(target),
      amount_minor: 1_000 + pick(5_000_000),
      currency: "INR",
      timestamp: iso(START + i * 12_000),
      channel: CHANNELS[pick(CHANNELS.length)],
      dataset_id,
    };
  });

  const as_of = iso(START);
  return {
    scenario: { schema_version: V, scenario_id: `SCN-generated-${accounts}`, dataset_id, synthetic: true },
    // By GEN-1 every account has a transfer, so replaying from there keeps the whole graph on screen.
    snapshots: [0.75, 1].map((share, i) => ({
      schema_version: V,
      snapshot_id: `GEN-${i + 1}`,
      graph_id: "G-generated",
      as_of: transactions[Math.floor(transactions.length * share) - 1]!.timestamp,
    })),
    transactions,
    // Every third account has no score, so the "unavailable" path is exercised too.
    riskScores: Array.from({ length: accounts }, (_, i) => i)
      .filter((i) => i % 3 !== 0)
      .map((i) => ({
        schema_version: V,
        score_id: `SYN-RS-${i}`,
        account_id: id(i),
        score: Math.round(random() * 100) / 100,
        model_version: "synthetic-generated-0",
        as_of,
      })),
  };
}
