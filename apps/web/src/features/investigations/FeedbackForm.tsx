/**
 * Reviewer decision on a case. It records an opinion and nothing else: no
 * account is blocked, frozen or changed.
 *
 * The two decision values are the ones the backend's investigation/feedback
 * schema allows (origin/backend, not on main yet; answers H-005).
 *
 * Live mode: the backend takes only the decision. It names the reviewer from
 * the request's auth and sets the time itself, so there is no reviewer field;
 * the acknowledgement shows the reviewer the server recorded.
 */
import { useId, useState } from "react";
import { useSourceMode } from "@/api/client";
import { FEEDBACK_DECISIONS, type FeedbackDecision } from "@/api/backendContracts";
import { useSubmitFeedback } from "@/api/mutations";
import { ProvenanceBadge } from "@/components/feedback/Provenance";
import { isApiProblem, isUnavailable } from "@/api/http";
import { Button } from "@/components/ui/button";
import { formatUtc } from "@/utils/time";

const LABELS: Record<FeedbackDecision, string> = { approve: "Approve", clear: "Clear" };
const DECISIONS = FEEDBACK_DECISIONS.map((value) => ({ value, label: LABELS[value] }));

interface Props {
  caseId: string;
  /** Held by the view so it survives a change of case. Kept in memory only, never in the URL or storage. */
  reviewerId: string;
  onReviewerId: (id: string) => void;
  /** What the decision is NOT about, e.g. "bystander account M": investigation/feedback can only name a case. */
  notOn?: string;
  /** Which values are awaited, and from whom. */
  awaiting?: string;
}

/** Give it `key={caseId}`: a decision or acknowledgement must never carry over to another case. */
export function FeedbackForm({ caseId, reviewerId, onReviewerId, notOn, awaiting = "Decision values as the backend allows them (H-005)." }: Props) {
  const [decision, setDecision] = useState<string | null>(null);
  const submit = useSubmitFeedback();
  const id = useId();
  const live = useSourceMode() === "live";
  const reviewer = reviewerId.trim();
  const ready = !!decision && (live || !!reviewer) && !submit.isPending;
  const ack = submit.data;

  return (
    <form
      aria-label="Reviewer decision"
      className="space-y-2 p-3 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        if (!ready) return;
        submit.mutate({
          schema_version: "1.0.0",
          case_id: caseId,
          decision,
          // Live: neither is sent; the server sets both (see the file comment).
          reviewed_at: new Date().toISOString().replace(/\.\d{3}Z$/, "Z"),
          reviewer_id: live ? "" : reviewer,
        });
      }}
    >
      <p id={`${id}-note`} className="text-xs text-fg-muted">
        {notOn ? <>This is a decision on case {caseId}, not on {notOn}. </> : "Reviewer decision only. "}
        <strong className="text-fg">No account action is taken.</strong> {awaiting}
      </p>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
        <fieldset aria-describedby={`${id}-note`} className="flex items-center gap-4">
          <legend className="sr-only">Reviewer decision, no account action</legend>
          {DECISIONS.map((d) => (
            <label key={d.value} className="flex items-center gap-1.5">
              <input
                type="radio"
                className="accent-accent"
                name={`${id}-decision`}
                value={d.value}
                checked={decision === d.value}
                onChange={() => setDecision(d.value)}
              />
              {d.label}
            </label>
          ))}
        </fieldset>
        {live ? (
          <span className="text-xs text-fg-muted">Reviewer: set by the API from your sign-in</span>
        ) : (
          <label className="flex items-center gap-1.5 text-xs text-fg-muted">
            Reviewer ID
            <input
              type="text"
              autoComplete="off"
              maxLength={64}
              className="h-7 w-40 rounded border border-control bg-surface-2 px-1.5 font-mono text-fg"
              value={reviewerId}
              onChange={(e) => onReviewerId(e.target.value)}
            />
          </label>
        )}
        <Button type="submit" size="sm" disabled={!ready}>
          {submit.isPending ? "Recording…" : "Record decision"}
        </Button>
      </div>
      {submit.isError && (
        <div role="alert" className="text-xs text-risk">
          <p>The decision was not recorded. Your entries are still here, so you can try again.</p>
          {(isApiProblem(submit.error) || isUnavailable(submit.error)) && <p className="mt-0.5 break-words font-mono text-fg-muted">{submit.error.message}</p>}
        </div>
      )}
      {ack && !submit.isPending && (
        <div role="status" className="rounded border border-border p-2 text-xs">
          <p className="mb-1 flex flex-wrap items-center gap-2">
            Audit event received
            {!live && <ProvenanceBadge kind="synthetic">Synthetic: nothing was saved</ProvenanceBadge>}
          </p>
          <dl className="grid grid-cols-[72px_1fr_72px_1fr] gap-x-2 font-mono">
            <dt className="text-fg-muted">Event</dt><dd className="truncate" title={ack.event_id}>{ack.event_id}</dd>
            <dt className="text-fg-muted">Case</dt><dd>{ack.case_id}</dd>
            <dt className="text-fg-muted">Action</dt><dd>{ack.action}</dd>
            <dt className="text-fg-muted">Reviewer</dt><dd className="truncate" title={ack.actor_id}>{ack.actor_id}</dd>
            <dt className="text-fg-muted">Time</dt><dd className="col-span-3">{formatUtc(ack.timestamp, { withDate: true })}</dd>
          </dl>
        </div>
      )}
    </form>
  );
}
