import { useMutation, useMutationState, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { getSource } from "../client";
import { qk } from "../queryKeys";
import type { CounterfactualRequest, CounterfactualResult, Feedback, SimulationConfiguration } from "../generated/contracts";
import type { BackendAfceRequest } from "../backendContracts";

/** What became of a submitted scenario. The UI never works out a result of its own. */
export type CounterfactualOutcome =
  | { kind: "result"; result: CounterfactualResult }
  /** The source has no result for this run and set of excluded accounts. */
  | { kind: "unavailable" }
  /** An answer came, but it no longer fits what is open, so it is not kept. */
  | { kind: "ignored"; reason: string };

/** The case, and the run its baseline shows, at one moment. */
export interface Baseline {
  caseId: string | null;
  runId: string | null;
}

/**
 * Decides what to keep of an answer, given the case and baseline run at the
 * moment it arrives. An answer that arrives after either changed is ignored, and
 * so is one that names another scenario or baseline than the request did.
 */
export function settleCounterfactual(
  req: CounterfactualRequest,
  caseId: string | null,
  result: CounterfactualResult | null,
  now: Baseline,
): CounterfactualOutcome {
  if (now.caseId !== caseId) return { kind: "ignored", reason: now.caseId ? `the case changed to ${now.caseId}` : "the case was closed" };
  if (now.runId !== req.run_id) {
    return { kind: "ignored", reason: now.runId ? `the baseline run changed to ${now.runId}` : `the replay left run ${req.run_id}` };
  }
  if (!result) return { kind: "unavailable" };
  if (result.scenario_id !== req.scenario_id || result.baseline_run_id !== req.run_id) {
    return { kind: "ignored", reason: `it names scenario ${result.scenario_id} on run ${result.baseline_run_id}, not what was sent` };
  }
  return { kind: "result", result };
}

/**
 * Prism. Each submission is its own scenario with its own ID, kept for the
 * session in the mutation cache under its case. The baseline is never touched.
 * `now` is asked for the case and run when the answer arrives, so it must read
 * the stores, not a render.
 */
export const useSubmitCounterfactual = (caseId: string | null, now: () => Baseline) =>
  useMutation({
    mutationKey: qk.counterfactuals(caseId ?? ""),
    gcTime: Infinity,
    mutationFn: async (req: CounterfactualRequest) =>
      settleCounterfactual(req, caseId, (await getSource().submitCounterfactual(req)) ?? null, now()),
  });

export interface CounterfactualScenario {
  request: CounterfactualRequest;
  status: "idle" | "pending" | "success" | "error";
  outcome: CounterfactualOutcome | undefined;
  submittedAt: number;
}

/** The scenarios submitted on a case, oldest first. */
export const useCounterfactuals = (caseId: string | null): CounterfactualScenario[] =>
  useMutationState({
    filters: { mutationKey: qk.counterfactuals(caseId ?? ""), exact: true },
    select: (m) => ({
      request: m.state.variables as CounterfactualRequest,
      status: m.state.status,
      outcome: m.state.data as CounterfactualOutcome | undefined,
      submittedAt: m.state.submittedAt,
    }),
  });

/**
 * A new scenario ID, made in the browser because the request needs one and no
 * contract says who assigns it (awaiting Aradhya and Shrikar, H-012).
 */
export const nextScenarioId = (qc: QueryClient) =>
  `SYN-CF-${qc.getMutationCache().findAll({ mutationKey: ["counterfactual"] }).length + 1}`;

/** Lab: starts an AFCE job. The API's answer seeds the job's status query, which then asks again on its own. */
export const useSubmitAfceJob = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (req: BackendAfceRequest) => getSource().submitAfceJob(req),
    onSuccess: (job) => qc.setQueryData(qk.afceJob(job.run_id), job),
  });
};

/** Lab, live: starts a run. Its status is asked for separately (useSimulationRun). */
export const useStartSimulationRun = () => useMutation({ mutationFn: (c: SimulationConfiguration) => getSource().startSimulationRun(c) });

/** Lab, fixture. Null: the fixture has no result for this configuration. No run is started. */
export const useSubmitSimulation = () =>
  useMutation({ mutationFn: async (c: SimulationConfiguration) => (await getSource().submitSimulation(c)) ?? null });

/** Human review. Shows the server acknowledgement; never takes account action. */
export const useSubmitFeedback = () => {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (fb: Feedback) => getSource().submitFeedback(fb),
    onSuccess: (_ack, fb) => qc.invalidateQueries({ queryKey: ["case", fb.case_id] }),
  });
};
