/**
 * Lab · AFCE job (live API only). Submits engine/afce-request to POST
 * /analysis/afce and follows the run's status from GET /analysis/afce/{run_id}
 * while it is queued or running. Every status, error and result is shown as the
 * API gave it; the fixture starts no job and says so.
 */
import { useId, useState } from "react";
import { getSource } from "@/api/client";
import type { BackendAfceJobStatus, BackendAfceRequest } from "@/api/backendContracts";
import { isApiProblem, isUnavailable } from "@/api/http";
import { useSubmitAfceJob } from "@/api/mutations";
import { AFCE_JOB_POLL_MS, useAfceJob, useAfceResult, useCandidateRings, useTransactions } from "@/api/queries";
import { LoadingState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { cn } from "@/utils/cn";
import { checkAfceJobForm, newRunId, ringKey, seedCandidates, type AfceJobForm, type AfceJobFormErrors } from "@/utils/afceJobForm";
import { formatUtc } from "@/utils/time";

export const AFCE_LIVE_ONLY = "AFCE jobs need the live API: the synthetic fixture runs no engine and starts no job.";
export const RUN_ID_NOTE = "Made in this browser: the API requires the caller to name the run.";
/** At most this many seed transfers are offered at once. */
export const SEED_LIMIT = 50;

/** As the source or the API gave it. */
export function problemText(error: unknown): string {
  if (isUnavailable(error)) return `Unavailable: ${error.reason}`;
  if (isApiProblem(error)) return error.message;
  return "The request failed.";
}

export function AfceJobPanel() {
  const live = getSource().mode === "live";
  return (
    <Panel title="AFCE job" actions={live ? undefined : <ProvenanceBadge kind="unavailable">Live API only</ProvenanceBadge>}>
      {live ? <AfceJobLive /> : <p className="p-3 text-xs text-fg-muted">{AFCE_LIVE_ONLY}</p>}
    </Panel>
  );
}

function AfceJobLive() {
  const rings = useCandidateRings();
  const transfers = useTransactions();
  const submit = useSubmitAfceJob();
  const [runId, setRunId] = useState(newRunId);
  const [form, setForm] = useState<AfceJobForm>({ ring: "", seeds: [], maxStates: "" });
  const [errors, setErrors] = useState<AfceJobFormErrors>({});
  const [tried, setTried] = useState(false);
  const [sent, setSent] = useState<BackendAfceRequest | null>(null);
  const id = useId();

  const ringList = rings.data ?? [];
  const ring = ringList.find((r) => ringKey(r) === form.ring) ?? null;
  const candidates = ring && transfers.data ? seedCandidates(ring, transfers.data) : [];

  const change = (next: AfceJobForm) => {
    setForm(next);
    if (tried) {
      const checked = checkAfceJobForm(next, ringList, transfers.data ?? [], runId);
      setErrors(checked.ok ? {} : checked.errors);
    }
  };

  let ringField: React.ReactNode;
  if (rings.isError) ringField = <p role="status">Rings: {problemText(rings.error)}</p>;
  else if (rings.isLoading) ringField = <LoadingState label="Loading rings…" />;
  else if (ringList.length === 0) ringField = <p role="status">The API supplied no candidate rings, so there is nothing to run AFCE on.</p>;
  else
    ringField = (
      <div className="space-y-0.5">
        <label htmlFor={`${id}-ring`} className="block text-fg">Ring and its snapshot</label>
        <select
          id={`${id}-ring`}
          name="ring"
          value={form.ring}
          aria-invalid={!!errors.ring}
          aria-describedby={errors.ring ? `${id}-ring-error` : undefined}
          onChange={(e) => change({ ...form, ring: e.target.value, seeds: [] })}
          className={cn("w-full rounded border bg-surface-2 px-2 py-1 font-mono", errors.ring ? "border-review" : "border-control")}
        >
          <option value="">Pick a ring</option>
          {ringList.map((r) => (
            <option key={ringKey(r)} value={ringKey(r)}>
              {r.ring_id} · snapshot {r.snapshot_id}
            </option>
          ))}
        </select>
        {errors.ring && <p id={`${id}-ring-error`} className="text-review">{errors.ring}</p>}
      </div>
    );

  let seedField: React.ReactNode = null;
  if (ring) {
    if (transfers.isError) seedField = <p role="status">Transfers: {problemText(transfers.error)}</p>;
    else if (transfers.isLoading) seedField = <LoadingState label="Loading transfers…" />;
    else if (candidates.length === 0) seedField = <p role="status">No loaded transfer touches this ring's accounts, so none can seed a run.</p>;
    else
      seedField = (
        <fieldset className="space-y-0.5" aria-describedby={errors.seeds ? `${id}-seeds-error` : undefined}>
          <legend className="text-fg">Seed transfers: loaded transfers that touch this ring's accounts</legend>
          <ul className="max-h-40 space-y-0.5 overflow-auto rounded border border-border p-1">
            {candidates.slice(0, SEED_LIMIT).map((t) => (
              <li key={t.transaction_id}>
                <label className="flex items-baseline gap-2">
                  <input
                    type="checkbox"
                    name="seed"
                    value={t.transaction_id}
                    checked={form.seeds.includes(t.transaction_id)}
                    onChange={(e) =>
                      change({
                        ...form,
                        seeds: e.target.checked ? [...form.seeds, t.transaction_id] : form.seeds.filter((s) => s !== t.transaction_id),
                      })
                    }
                  />
                  <span className="font-mono">{t.transaction_id}</span>
                  <span className="text-fg-muted">
                    {t.source_account_id} → {t.destination_account_id} · {formatUtc(t.timestamp)}
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {candidates.length > SEED_LIMIT && <p className="text-fg-muted">Showing the first {SEED_LIMIT} of {candidates.length}.</p>}
          {errors.seeds && <p id={`${id}-seeds-error`} className="text-review">{errors.seeds}</p>}
        </fieldset>
      );
  }

  return (
    <div className="space-y-3 p-3 text-xs">
      <form
        aria-label="AFCE job"
        noValidate
        className="space-y-2"
        onSubmit={(e) => {
          e.preventDefault();
          setTried(true);
          const checked = checkAfceJobForm(form, ringList, transfers.data ?? [], runId);
          if (!checked.ok) {
            setErrors(checked.errors);
            return;
          }
          setErrors({});
          setSent(checked.request);
          submit.mutate(checked.request);
          // A new job gets a new run ID; the API refuses one ID with two payloads.
          setRunId(newRunId());
        }}
      >
        {ringField}
        {seedField}
        <div className="space-y-0.5">
          <label htmlFor={`${id}-max`} className="block text-fg">max_states (whole number, 1 or more)</label>
          <input
            id={`${id}-max`}
            name="max_states"
            inputMode="numeric"
            autoComplete="off"
            value={form.maxStates}
            aria-invalid={!!errors.maxStates}
            aria-describedby={errors.maxStates ? `${id}-max-error` : undefined}
            onChange={(e) => change({ ...form, maxStates: e.target.value })}
            className={cn("w-full rounded border bg-surface-2 px-2 py-1 font-mono", errors.maxStates ? "border-review" : "border-control")}
          />
          {errors.maxStates && <p id={`${id}-max-error`} className="text-review">{errors.maxStates}</p>}
        </div>
        <div>
          <p className="text-fg">
            run_id <span className="font-mono">{runId}</span>
          </p>
          <p className="text-fg-muted">{RUN_ID_NOTE}</p>
        </div>
        <p className="text-fg-muted">Checked against engine/afce-request before anything is sent.</p>
        <Button type="submit" size="sm" disabled={submit.isPending || ringList.length === 0}>
          Submit AFCE job
        </Button>
      </form>
      <JobStatus sent={sent} pending={submit.isPending} error={submit.isError ? submit.error : null} />
    </div>
  );
}

function JobStatus({ sent, pending, error }: { sent: BackendAfceRequest | null; pending: boolean; error: unknown }) {
  const job = useAfceJob(sent && !pending && !error ? sent.run_id : null);
  let body: React.ReactNode;
  if (!sent) body = <p className="text-fg-muted">No AFCE job submitted yet.</p>;
  else if (pending) body = <p>Sending the job to the API…</p>;
  else if (error) body = <p>The API did not take the job: {problemText(error)}</p>;
  else if (job.isError)
    body = (
      <p>
        Status: {problemText(job.error)}{" "}
        <Button size="sm" variant="ghost" className="h-5 px-1.5 text-[11px]" onClick={() => void job.refetch()}>
          Try again
        </Button>
      </p>
    );
  else if (job.isLoading) body = <p>Asking the API for the status…</p>;
  else if (job.data === null) body = <p>The API has no run {sent.run_id}.</p>;
  else if (job.data) body = <JobState job={job.data} checkedAt={job.dataUpdatedAt} />;

  return (
    <section aria-label="AFCE job status" className="space-y-1 rounded border border-border p-2">
      <h3 className="font-bold text-fg">Job status</h3>
      {sent && (
        <p className="font-mono text-fg-muted">
          {sent.run_id} · ring {sent.ring_id} · snapshot {sent.snapshot_id} · {sent.seed_transaction_ids.length} seed{" "}
          {sent.seed_transaction_ids.length === 1 ? "transfer" : "transfers"} · max_states {sent.max_states}
        </p>
      )}
      <div role="status" aria-live="polite">{body}</div>
    </section>
  );
}

function JobState({ job, checkedAt }: { job: BackendAfceJobStatus; checkedAt: number }) {
  const waiting = job.status === "queued" || job.status === "running";
  return (
    <div className="space-y-1">
      <p>
        Status from the API: <strong className="font-mono">{job.status}</strong>
        <span className="text-fg-muted"> · checked {formatUtc(new Date(checkedAt).toISOString())}</span>
      </p>
      {waiting && <p className="text-fg-muted">Asking again every {AFCE_JOB_POLL_MS / 1000} s while it is queued or running.</p>}
      {job.status === "failed" &&
        (job.error ? (
          <p>
            Error from the API: <span className="font-mono">{job.error.code}</span> · {job.error.message}
          </p>
        ) : (
          <p><Missing what="The API sent no error for this failed run." /></p>
        ))}
      {job.status === "completed" && <RunResult runId={job.run_id} />}
    </div>
  );
}

function RunResult({ runId }: { runId: string }) {
  const result = useAfceResult(runId);
  if (result.isError) return <p>Result: {problemText(result.error)}</p>;
  if (result.isLoading) return <p>Loading the result…</p>;
  if (!result.data) return <p><Missing what="The API serves no result for this run." /></p>;
  const r = result.data;
  return (
    <dl className="grid grid-cols-[120px_1fr] gap-y-0.5" aria-label={`AFCE result for ${runId}`}>
      <dt className="text-fg-muted">Allocation IDs</dt>
      <dd>{r.allocation_ids.length ? `${r.allocation_ids.length} listed` : <Missing what="none listed" />}</dd>
      <dt className="text-fg-muted">Evidence</dt>
      <dd className="font-mono">{r.evidence_ids.length ? r.evidence_ids.join(", ") : <Missing what="none listed" />}</dd>
      <dt className="text-fg-muted">Budget exhausted</dt>
      <dd>{r.budget_exhausted ? "yes" : "no"} (as supplied)</dd>
    </dl>
  );
}
