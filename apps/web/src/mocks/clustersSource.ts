/** Fixture DataSource for the ring views: 250 synthetic accounts in four candidate rings. No cases, scores or runs. */
import type { DataSource } from "@/api/source";
import { mockSource } from "@/api/mockSource";
import { CLUSTERS_FIXTURE, syntheticClusters } from "./fixtures/syntheticClusters";

/** True for VITE_FIXTURE=synthetic-clusters. Anything else keeps the normal choice. */
export const isClustersFixture = (value: string | undefined) => value === CLUSTERS_FIXTURE;

export function createClustersSource(): DataSource {
  const fx = syntheticClusters();
  const none = async () => [];
  const missing = async () => undefined;
  return {
    ...mockSource,
    label: "Synthetic fixture (250 accounts)",
    getScenario: async () => fx.scenario,
    listSnapshots: async () => fx.snapshots,
    listTransactions: async ({ asOf }) => (asOf ? fx.transactions.filter((t) => t.timestamp <= asOf) : fx.transactions),
    listRiskScores: none,
    listCases: none,
    getCase: missing,
    listCandidateRings: async (snapshotId) => (snapshotId ? fx.candidateRings.filter((r) => r.snapshot_id === snapshotId) : fx.candidateRings),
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
