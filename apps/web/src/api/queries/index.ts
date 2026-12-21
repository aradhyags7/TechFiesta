import { useQuery } from "@tanstack/react-query";
import { getSource } from "../client";
import { qk } from "../queryKeys";

const src = () => getSource();

export const useScenario = () => useQuery({ queryKey: qk.scenario(), queryFn: () => src().getScenario() });
export const useSnapshots = () => useQuery({ queryKey: qk.snapshots(), queryFn: () => src().listSnapshots() });
export const useTransactions = (asOf?: string) =>
  useQuery({ queryKey: qk.transactions(asOf), queryFn: () => src().listTransactions({ asOf }) });
export const useCases = () => useQuery({ queryKey: qk.cases(), queryFn: () => src().listCases() });
export const useCase = (caseId: string | null) =>
  useQuery({ queryKey: qk.case(caseId ?? ""), queryFn: () => src().getCase(caseId!), enabled: !!caseId });
export const useCandidateRings = (snapshotId?: string) =>
  useQuery({ queryKey: qk.rings(snapshotId), queryFn: () => src().listCandidateRings(snapshotId) });
export const useRiskScores = (accountIds: string[]) =>
  useQuery({
    queryKey: qk.riskScores(accountIds),
    queryFn: () => src().listRiskScores(accountIds),
    enabled: accountIds.length > 0,
  });
export const useAccountRoles = (ringId: string | null, snapshotId: string | null) =>
  useQuery({
    queryKey: qk.roles(ringId ?? "", snapshotId ?? ""),
    queryFn: () => src().listAccountRoles(ringId!, snapshotId!),
    enabled: !!ringId && !!snapshotId,
  });
export const useAfceResult = (runId: string | null) =>
  useQuery({ queryKey: qk.afce(runId ?? ""), queryFn: () => src().getAfceResult(runId!), enabled: !!runId });
export const useFlowAllocations = (runId: string | null) =>
  useQuery({ queryKey: qk.allocations(runId ?? ""), queryFn: () => src().listFlowAllocations(runId!), enabled: !!runId });
export const useSearchMetrics = (runId: string | null) =>
  useQuery({ queryKey: qk.searchMetrics(runId ?? ""), queryFn: () => src().getSearchMetrics(runId!), enabled: !!runId });
export const useEvidence = (ids: string[]) =>
  useQuery({ queryKey: qk.evidence(ids), queryFn: () => src().listEvidence(ids), enabled: ids.length > 0 });
export const useBystanders = (runId: string | null) =>
  useQuery({ queryKey: qk.bystanders(runId ?? ""), queryFn: () => src().listBystanderAssessments(runId!), enabled: !!runId });
export const useExplanations = (caseId: string | null) =>
  useQuery({ queryKey: qk.explanations(caseId ?? ""), queryFn: () => src().listExplanations(caseId!), enabled: !!caseId });
export const useTimeline = (ringId: string | null) =>
  useQuery({ queryKey: qk.timeline(ringId ?? ""), queryFn: () => src().getTimeline(ringId!), enabled: !!ringId });
export const useEmergence = (ringId: string | null) =>
  useQuery({ queryKey: qk.emergence(ringId ?? ""), queryFn: () => src().getEmergence(ringId!), enabled: !!ringId });
export const useFingerprints = () => useQuery({ queryKey: qk.fingerprints(), queryFn: () => src().listFingerprints() });
export const useNetworkLinks = () => useQuery({ queryKey: qk.networkLinks(), queryFn: () => src().listNetworkLinks() });
