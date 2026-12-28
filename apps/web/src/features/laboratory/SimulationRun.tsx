/**
 * Lab · a simulation request on the live API. POST /simulations starts a run,
 * and GET /simulations/{run_id} says how it is going. Everything shown about the
 * run is the API's answer. What was typed is shown only as what was sent: the
 * API does not say whether it used the scenario, seed or event count, and it
 * serves no simulation/simulation-result (H-013).
 */
import type { CreateRunResponse } from "@/api/httpSource";
import type { SimulationConfiguration } from "@/api/generated/contracts";
import { AFCE_JOB_POLL_MS, useSimulationRun } from "@/api/queries";
import { Missing } from "@/components/feedback/Provenance";
import { Button } from "@/components/ui/button";
import { formatUtc } from "@/utils/time";
import { problemText } from "./AfceJob";

export const NOT_CONFIRMED = "The API's answer does not mention scenario_id, seed or event_count, so nothing confirms that this run used them (H-013).";
export const NO_RESULT = "The API serves no simulation result for a run, so there is no event count to show (H-013).";

export function SimulationRunSteps({
  sent,
  run,
  pending,
  error,
}: {
  sent: SimulationConfiguration | null;
  run: CreateRunResponse | undefined;
  pending: boolean;
  error: unknown;
}) {
  if (!sent) return <p className="p-3 text-xs text-fg-muted">No configuration sent yet.</p>;
  return (
    <ol className="space-y-2 p-3 text-xs" aria-label="Request steps">
      <li>
        <p className="text-fg">1. Configuration checked and sent</p>
        <p className="font-mono text-fg-muted">
          scenario_id {sent.scenario_id} · seed {sent.seed} · event_count {sent.event_count}
        </p>
      </li>
      <li>
        <p className="text-fg">2. Answer from the API</p>
        <div role="status" aria-live="polite" className="text-fg-muted">
          {pending ? (
            <p>Waiting for the API.</p>
          ) : error ? (
            <p>The API did not start a run: {problemText(error)}</p>
          ) : run ? (
            <>
              <p className="break-words">
                Started run <span className="font-mono">{run.run_id}</span> on dataset <span className="font-mono">{run.dataset_id}</span>, snapshot{" "}
                <span className="font-mono">{run.snapshot_id}</span>, case <span className="font-mono">{run.case_id}</span>.
              </p>
              <p>{NOT_CONFIRMED}</p>
            </>
          ) : null}
        </div>
      </li>
      {run && !pending && !error && (
        <li>
          <p className="text-fg">3. Run status</p>
          <RunState run={run} />
        </li>
      )}
    </ol>
  );
}

function RunState({ run }: { run: CreateRunResponse }) {
  const state = useSimulationRun(run.run_id);
  if (state.isError) {
    return (
      <p className="text-fg-muted">
        Status: {problemText(state.error)}{" "}
        <Button size="sm" variant="ghost" className="h-5 px-1.5 text-[11px]" onClick={() => void state.refetch()}>
          Try again
        </Button>
      </p>
    );
  }
  if (state.data === null) return <p className="text-fg-muted">The API has no run {run.run_id}.</p>;
  // Until the first status answer, the one the API gave when it started the run.
  const status = state.data?.status ?? run.status;
  return (
    <div className="space-y-1 text-fg-muted">
      <p role="status" aria-live="polite">
        Status from the API: <strong className="font-mono text-fg">{status}</strong>
      </p>
      {state.data && <p>Checked {formatUtc(new Date(state.dataUpdatedAt).toISOString())}.</p>}
      {(status === "queued" || status === "running") && <p>Asking again every {AFCE_JOB_POLL_MS / 1000} s while it is queued or running.</p>}
      {status === "failed" && <p><Missing what="The API sent no reason for the failure." /></p>}
      {status === "completed" && <p><Missing /> {NO_RESULT}</p>}
    </div>
  );
}
