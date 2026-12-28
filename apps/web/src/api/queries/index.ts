import { queryOptions, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useRiskScoreTime } from "@/hooks/useRiskScoreTime";
import { getSource } from "../client";
import { qk } from "../queryKeys";

const src = () => getSource();

/** Shared by the hooks below and by resolveCaseContext, so both use one cache entry. */
export const caseQuery = (caseId: string) =>
  // TanStack Query treats `undefined` as an error, so an unknown case is cached as null.
  queryOptions({ queryKey: qk.case(caseId), queryFn: async () => (await src().getCase(caseId)) ?? null });
export const candidateRingsQuery = (snapshotId?: string) =>
  queryOptions({ queryKey: qk.rings(snapshotId), queryFn: () => src().listCandidateRings(snapshotId) });
/**
 * A failed snapshots answer is not fetched again when another view mounts
 * (retryOnMount: false): the live source keeps it until Try again, a stream
 * reconnect or a mode switch, which invalidate or clear the cache. Without this,
 * each new observer refetched it and flipped the views from Unavailable to loading.
 */
export const snapshotsQuery = () => queryOptions({ queryKey: qk.snapshots(), queryFn: () => src().listSnapshots(), retryOnMount: false });
export const casesQuery = () => queryOptions({ queryKey: qk.cases(), queryFn: () => src().listCases() });
export const afceQuery = (runId: string) =>
  queryOptions({ queryKey: qk.afce(runId), queryFn: async () => (await src().getAfceResult(runId)) ?? null });
/** A run with no metrics is cached as null: missing, not an error. */
export const searchMetricsQuery = (runId: string) =>
  queryOptions({ queryKey: qk.searchMetrics(runId), queryFn: async () => (await src().getSearchMetrics(runId)) ?? null });
export const transactionsQuery = (asOf?: string, cursor?: string) =>
  queryOptions({
    queryKey: [...qk.transactions(asOf), cursor ?? null] as const,
    queryFn: () => src().listTransactions({ asOf, cursor }),
  });
export const rolesQuery = (ringId: string, snapshotId: string) =>
  queryOptions({ queryKey: qk.roles(ringId, snapshotId), queryFn: () => src().listAccountRoles(ringId, snapshotId) });
export const evidenceQuery = (ids: string[]) =>
  queryOptions({ queryKey: qk.evidence(ids), queryFn: () => src().listEvidence(ids) });
/**
 * Withheld planted truth, for the Lab's evaluation mode ONLY. Never kept once
 * nothing shows it (gcTime 0), so hiding it also drops it from the cache.
 * tests/unit/lab.test.tsx fails if any other view uses it.
 */
export const groundTruthQuery = (scenarioId: string) =>
  queryOptions({
    queryKey: qk.groundTruth(scenarioId),
    queryFn: async () => (await src().getGroundTruth(scenarioId)) ?? null,
    gcTime: 0,
    staleTime: 0,
  });

export const useScenario = () => useQuery({ queryKey: qk.scenario(), queryFn: () => src().getScenario() });
export const useSnapshots = () => useQuery(snapshotsQuery());
export const useTransactions = (asOf?: string, cursor?: string) => useQuery(transactionsQuery(asOf, cursor));
export const useCases = () => useQuery(casesQuery());
export const useCase = (caseId: string | null) =>
  useQuery({ ...caseQuery(caseId ?? ""), enabled: !!caseId });
export const useCandidateRings = (snapshotId?: string) =>
  useQuery(candidateRingsQuery(snapshotId));
type RiskScoresKey = ReturnType<typeof qk.riskScores>;
/**
 * Live: asked as of the replay time while a replay is loaded, as of now when none
 * is (hooks/useRiskScoreTime). While the next replay time loads, the answer for
 * the same accounts at an earlier replay time stays on screen: never a later one,
 * and never one asked as of now.
 */
export function useRiskScores(accountIds: string[]) {
  const time = useRiskScoreTime();
  const asOf = time.ask ? time.asOf : undefined;
  const key = qk.riskScores(accountIds, asOf);
  return useQuery({
    queryKey: key,
    queryFn: () => src().listRiskScores(accountIds, asOf),
    enabled: accountIds.length > 0 && time.ask,
    placeholderData: (previous, previousQuery) => {
      const before = previousQuery?.queryKey as RiskScoresKey | undefined;
      const earlier = before?.[2].asOf;
      const sameAccounts = before !== undefined && before[1].join(",") === key[1].join(",");
      return time.ask && asOf && earlier && earlier <= asOf && sameAccounts ? previous : undefined;
    },
  });
}
export const useAccountRoles = (ringId: string | null, snapshotId: string | null) =>
  useQuery({ ...rolesQuery(ringId ?? "", snapshotId ?? ""), enabled: !!ringId && !!snapshotId });
export const useAfceResult = (runId: string | null) =>
  useQuery({ ...afceQuery(runId ?? ""), enabled: !!runId });
export const useFlowAllocations = (runId: string | null) =>
  useQuery({ queryKey: qk.allocations(runId ?? ""), queryFn: () => src().listFlowAllocations(runId!), enabled: !!runId });
export const useSearchMetrics = (runId: string | null) =>
  useQuery({ ...searchMetricsQuery(runId ?? ""), enabled: !!runId });
export const useEvidence = (ids: string[]) =>
  useQuery({ ...evidenceQuery(ids), enabled: ids.length > 0 });
export const useBystanders = (runId: string | null) =>
  useQuery({ queryKey: qk.bystanders(runId ?? ""), queryFn: () => src().listBystanderAssessments(runId!), enabled: !!runId });
export const useExplanations = (caseId: string | null) =>
  useQuery({ queryKey: qk.explanations(caseId ?? ""), queryFn: () => src().listExplanations(caseId!), enabled: !!caseId });
/** A ring with no timeline or emergence record is cached as null, not treated as an error. */
export const useTimeline = (ringId: string | null) =>
  useQuery({ queryKey: qk.timeline(ringId ?? ""), queryFn: async () => (await src().getTimeline(ringId!)) ?? null, enabled: !!ringId });
export const useEmergence = (ringId: string | null) =>
  useQuery({ queryKey: qk.emergence(ringId ?? ""), queryFn: async () => (await src().getEmergence(ringId!)) ?? null, enabled: !!ringId });
export const useFingerprints = () => useQuery({ queryKey: qk.fingerprints(), queryFn: () => src().listFingerprints() });
export const useNetworkLinks = () => useQuery({ queryKey: qk.networkLinks(), queryFn: () => src().listNetworkLinks() });
export const useOperations = () => useQuery({ queryKey: qk.operations(), queryFn: () => src().listOperations() });

/** How often Telemetry asks the API for its measurements while the view is open. */
export const ENGINE_TELEMETRY_POLL_MS = 5_000;
/** GET /telemetry, asked again every ENGINE_TELEMETRY_POLL_MS until an answer fails. */
export const useEngineTelemetry = () =>
  useQuery({
    queryKey: qk.engineTelemetry(),
    queryFn: () => src().getEngineTelemetry(),
    staleTime: 0,
    refetchInterval: (q) => (q.state.status === "error" ? false : ENGINE_TELEMETRY_POLL_MS),
  });

/** A run with no run context is cached as null: not supplied, not an error. */
export const runContextQuery = (runId: string) =>
  queryOptions({ queryKey: qk.runContext(runId), queryFn: async () => (await src().getAfceRunContext(runId)) ?? null });

/** /accounts at a snapshot, a page at a time ("Load more" asks for the next cursor). */
export const useAccounts = (snapshotId: string | null) =>
  useInfiniteQuery({
    queryKey: qk.accounts(snapshotId ?? ""),
    queryFn: ({ pageParam }) => src().listAccounts(snapshotId!, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.nextCursor ?? undefined,
    enabled: !!snapshotId,
  });
/** An account the API does not have is cached as null, not treated as an error. */
export const useAccount = (accountId: string | null, snapshotId: string | null) =>
  useQuery({
    queryKey: qk.account(accountId ?? "", snapshotId ?? ""),
    queryFn: async () => (await src().getAccount(accountId!, snapshotId!)) ?? null,
    enabled: !!accountId && !!snapshotId,
  });
export const useCounterparties = (accountId: string | null, snapshotId: string | null, enabled = true) =>
  useInfiniteQuery({
    queryKey: qk.counterparties(accountId ?? "", snapshotId ?? ""),
    queryFn: ({ pageParam }) => src().listCounterparties(accountId!, snapshotId!, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.nextCursor ?? undefined,
    enabled: enabled && !!accountId && !!snapshotId,
  });

/** How often the Lab asks for an AFCE job's status while it is queued or running. */
export const AFCE_JOB_POLL_MS = 2_000;
/**
 * An AFCE job's status, asked again every AFCE_JOB_POLL_MS while the API says
 * queued or running, and never after completed, failed, no such run (null) or an
 * error. Each answer is shown as the API gave it.
 */
export const useAfceJob = (runId: string | null) =>
  useQuery({
    queryKey: qk.afceJob(runId ?? ""),
    queryFn: async () => (await src().getAfceJob(runId!)) ?? null,
    enabled: !!runId,
    staleTime: 0,
    retry: false,
    refetchInterval: (q) => {
      const status = q.state.status === "success" ? q.state.data?.status : undefined;
      return status === "queued" || status === "running" ? AFCE_JOB_POLL_MS : false;
    },
  });
/** A simulation run's status, asked again on the same rule as useAfceJob. */
export const useSimulationRun = (runId: string | null) =>
  useQuery({
    queryKey: qk.simulationRun(runId ?? ""),
    queryFn: async () => (await src().getSimulationRun(runId!)) ?? null,
    enabled: !!runId,
    staleTime: 0,
    retry: false,
    refetchInterval: (q) => {
      const status = q.state.status === "success" ? q.state.data?.status : undefined;
      return status === "queued" || status === "running" ? AFCE_JOB_POLL_MS : false;
    },
  });
/** A case with no report is cached as null. The payload is checked by utils/report.ts before use. */
export const useReport = (caseId: string | null) =>
  useQuery({ queryKey: qk.report(caseId ?? ""), queryFn: async () => (await src().getReport(caseId!)) ?? null, enabled: !!caseId });
