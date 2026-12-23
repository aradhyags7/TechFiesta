/** Fixture DataSource backed by a generated synthetic network. It has no cases, rings or runs. */
import type { DataSource } from "@/api/source";
import { mockSource } from "@/api/mockSource";
import { generateSyntheticNetwork } from "./fixtures/syntheticNetwork";

/** Reads "synthetic-5000". Anything else means the normal demo fixture. */
export function parseFixtureSize(value: string | undefined): number | null {
  const n = Number(value?.match(/^synthetic-(\d+)$/)?.[1]);
  return n >= 2 ? n : null;
}

export function createGeneratedSource(accounts: number): DataSource {
  const net = generateSyntheticNetwork(accounts);
  const none = async () => [];
  const missing = async () => undefined;
  return {
    ...mockSource,
    label: `Synthetic fixture (${accounts.toLocaleString("en")} generated accounts)`,
    getScenario: async () => net.scenario,
    listSnapshots: async () => net.snapshots,
    listTransactions: async ({ asOf }) => (asOf ? net.transactions.filter((t) => t.timestamp <= asOf) : net.transactions),
    listRiskScores: async (ids) => {
      const wanted = new Set(ids);
      return net.riskScores.filter((s) => wanted.has(s.account_id));
    },
    listCases: none,
    getCase: missing,
    listCandidateRings: none,
    listAccountRoles: none,
    getAfceResult: missing,
    listFlowAllocations: none,
    getSearchMetrics: missing,
    listEvidence: none,
    listBystanderAssessments: none,
    listExplanations: none,
    getTimeline: missing,
    getEmergence: missing,
    listFingerprints: none,
    listNetworkLinks: none,
  };
}
