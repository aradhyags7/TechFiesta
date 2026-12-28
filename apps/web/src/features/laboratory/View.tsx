/**
 * M6 · Stratum Lab. A simulation configuration checked against
 * simulation/configuration, what became of the request, an AFCE job on the live
 * API (AfceJob.tsx), replay controls for the dataset the simulation result
 * names, and an evaluation mode.
 *
 * Fixture mode starts no job: the configuration is looked up among synthetic
 * ones, and the lifecycle says so. The live API starts a run (SimulationRun.tsx)
 * and serves no simulation result, so replay and evaluation stay off there.
 * Ground truth is withheld until detection
 * output has been captured AND the evaluation toggle is turned on; it is
 * hidden again, and dropped from the cache, when the case or dataset changes,
 * when output is captured again, and when the view is left.
 */
import { useEffect, useId, useRef, useState } from "react";
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { getSource, useSourceMode } from "@/api/client";
import type { SimulationConfiguration, SimulationResult } from "@/api/generated/contracts";
import { useStartSimulationRun, useSubmitSimulation } from "@/api/mutations";
import { afceQuery, candidateRingsQuery, casesQuery, evidenceQuery, groundTruthQuery, snapshotsQuery, useScenario } from "@/api/queries";
import { qk } from "@/api/queryKeys";
import { ReplayControls } from "@/components/controls/ReplayControls";
import { ErrorState, LoadingState, Missing, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { useInvestigation } from "@/stores/investigation";
import { isReplaying, usePlayback } from "@/stores/playback";
import { cn } from "@/utils/cn";
import { detectionOutput, type DetectionCapture } from "@/utils/detectionCapture";
import { checkSimulationForm, type SimulationForm, type SimulationFormErrors } from "@/utils/simulationConfig";
import { formatUtc } from "@/utils/time";
import { AfceJobPanel } from "./AfceJob";
import { SimulationRunSteps } from "./SimulationRun";

export const FIXTURE_DEMO = "Fixture demo: no backend job was started";
export const NO_LIVE_RESULT = "Unavailable: the API serves no simulation result, so there is no dataset to replay or evaluate here (H-013).";
export const REVEAL = "Reveal ground truth (evaluation mode)";

/** Freezes what the detection views had by `asOf`, from the same queries they use. */
export async function captureDetection(qc: QueryClient, asOf: string | null): Promise<DetectionCapture> {
  const [snapshots, rings, cases] = await Promise.all([
    qc.fetchQuery(snapshotsQuery()),
    qc.fetchQuery(candidateRingsQuery()),
    qc.fetchQuery(casesQuery()),
  ]);
  const ids = [...new Set(cases.flatMap((c) => c.evidence_ids))];
  const evidence = ids.length > 0 ? await qc.fetchQuery(evidenceQuery(ids)) : [];
  const results = await Promise.all([...new Set(evidence.map((e) => e.run_id))].map((id) => qc.fetchQuery(afceQuery(id))));
  const runSnapshot = new Map(results.flatMap((r) => (r ? [[r.run_id, r.snapshot_id] as const] : [])));
  return detectionOutput({ asOf, snapshots, rings, evidence, runSnapshot });
}

/** Another data source starts the Lab afresh, so nothing sent to one is shown as the other's. */
export function LaboratoryView() {
  const mode = useSourceMode();
  return <Laboratory key={mode} live={mode === "live"} />;
}

function Laboratory({ live }: { live: boolean }) {
  const qc = useQueryClient();
  const caseId = useInvestigation((s) => s.caseId);
  const loadedDataset = useScenario().data?.dataset_id ?? null;
  const simulate = useSubmitSimulation();
  const start = useStartSimulationRun();
  const [sent, setSent] = useState<SimulationConfiguration | null>(null);
  const result = simulate.data; // undefined: none yet; null: no result for the configuration
  const dataset = result && result.dataset_id === loadedDataset ? result.dataset_id : null;

  const [capture, setCapture] = useState<DetectionCapture | null>(null);
  const [capturing, setCapturing] = useState(false);
  const [reveal, setReveal] = useState(false);

  // Another case or dataset: hide the ground truth. Another dataset: the capture no longer applies either.
  const [seen, setSeen] = useState({ caseId, dataset });
  if (seen.caseId !== caseId || seen.dataset !== dataset) {
    setSeen({ caseId, dataset });
    setReveal(false);
    if (seen.dataset !== dataset) setCapture(null);
  }
  const context = useRef({ caseId, dataset });
  useEffect(() => {
    context.current = { caseId, dataset };
  });

  const onCapture = () => {
    const started = { caseId, dataset };
    const { status, asOf } = usePlayback.getState();
    setReveal(false);
    setCapturing(true);
    void captureDetection(qc, isReplaying({ status, asOf }) ? asOf : null)
      .then((c) => {
        if (context.current.caseId === started.caseId && context.current.dataset === started.dataset) setCapture(c);
      })
      .catch(() => setCapture(null))
      .finally(() => setCapturing(false));
  };

  return (
    <div className="grid h-full grid-cols-[340px_minmax(0,1fr)] gap-3 overflow-auto p-3">
      <div className="flex min-h-0 flex-col gap-3 overflow-y-auto [&>*]:shrink-0">
        <Panel title="Simulation configuration">
          <ConfigForm
            pending={live ? start.isPending : simulate.isPending}
            onSubmit={(c) => {
              setSent(c);
              if (live) start.mutate(c);
              else simulate.mutate(c);
            }}
          />
        </Panel>
        <Panel title="Job lifecycle" actions={live ? undefined : <ProvenanceBadge kind="synthetic">{FIXTURE_DEMO}</ProvenanceBadge>}>
          {live ? (
            <SimulationRunSteps sent={sent} run={start.data} pending={start.isPending} error={start.isError ? start.error : null} />
          ) : (
            <Lifecycle sent={sent} status={simulate.status} result={result} />
          )}
        </Panel>
        <AfceJobPanel />
      </div>

      <div className="flex min-h-0 flex-col gap-3">
        <Panel title="Replay" actions={<ReplayControls disabled={!dataset} />}>
          <p className="px-3 py-2 text-xs text-fg-muted">
            {live ? NO_LIVE_RESULT : <DatasetNote result={result} loadedDataset={loadedDataset} dataset={dataset} />}
          </p>
        </Panel>

        <Panel title="Evaluation mode" className="min-h-0 flex-1" actions={<ProvenanceBadge kind="synthetic">Synthetic data</ProvenanceBadge>}>
          <div className="flex h-full min-h-0 flex-col gap-3 overflow-auto p-3 text-xs">
            <div className="flex flex-wrap items-center gap-3">
              <Button size="sm" disabled={!dataset || capturing} onClick={onCapture}>
                {capture ? "Capture detection output again" : "Capture detection output"}
              </Button>
              <span role="status" className="text-fg-muted">
                {capturing ? "Capturing…" : capture ? captureText(capture) : "Nothing captured yet."}
              </span>
            </div>
            <RevealToggle checked={reveal} disabled={!capture || !dataset} onChange={setReveal} />
            {capture && <CaptureLists capture={capture} />}
            {reveal && capture && result && dataset && <GroundTruthComparison scenarioId={result.scenario_id} capture={capture} />}
          </div>
        </Panel>
      </div>
    </div>
  );
}

function captureText(c: DetectionCapture): string {
  const at = c.asOf ? `at replay time ${formatUtc(c.asOf)}` : "with no replay running, so everything loaded";
  return `Captured ${at}${c.snapshotId ? ` (snapshot ${c.snapshotId})` : ", before the first snapshot"}.`;
}

function ConfigForm({ pending, onSubmit }: { pending: boolean; onSubmit: (c: SimulationConfiguration) => void }) {
  const loaded = useScenario().data?.scenario_id;
  const [form, setForm] = useState<SimulationForm | null>(null);
  const [errors, setErrors] = useState<SimulationFormErrors>({});
  const [tried, setTried] = useState(false);
  const id = useId();
  const value = form ?? { scenario_id: loaded ?? "", seed: "", event_count: "" };

  const change = (k: keyof SimulationForm, v: string) => {
    const next = { ...value, [k]: v };
    setForm(next);
    if (tried) {
      const checked = checkSimulationForm(next);
      setErrors(checked.ok ? {} : checked.errors);
    }
  };

  const field = (k: keyof SimulationForm, label: string, inputMode?: "numeric") => (
    <div className="space-y-0.5">
      <label htmlFor={`${id}-${k}`} className="block text-fg">{label}</label>
      <input
        id={`${id}-${k}`}
        name={k}
        inputMode={inputMode}
        autoComplete="off"
        value={value[k]}
        aria-invalid={!!errors[k]}
        aria-describedby={errors[k] ? `${id}-${k}-error` : undefined}
        onChange={(e) => change(k, e.target.value)}
        className={cn("w-full rounded border bg-surface-2 px-2 py-1 font-mono", errors[k] ? "border-review" : "border-control")}
      />
      {errors[k] && <p id={`${id}-${k}-error`} className="text-review">{errors[k]}</p>}
    </div>
  );

  return (
    <form
      aria-label="Simulation configuration"
      noValidate
      className="space-y-2 p-3 text-xs"
      onSubmit={(e) => {
        e.preventDefault();
        setTried(true);
        const checked = checkSimulationForm(value);
        if (!checked.ok) {
          setErrors(checked.errors);
          const first = Object.keys(checked.errors)[0];
          (e.currentTarget.elements.namedItem(first!) as HTMLInputElement | null)?.focus();
          return;
        }
        setErrors({});
        onSubmit(checked.configuration);
      }}
    >
      {field("scenario_id", "scenario_id")}
      {field("seed", "seed (whole number, 0 or more)", "numeric")}
      {field("event_count", "event_count (whole number, 0 or more)", "numeric")}
      <p className="text-fg-muted">Checked against simulation/configuration before anything is sent.</p>
      {getSource().mode === "fixture" && (
        <p className="text-fg-muted">The fixture has a synthetic result for one configuration only: SCN-layered-01, seed 7, 17 events.</p>
      )}
      <Button type="submit" size="sm" disabled={pending}>Request simulation</Button>
    </form>
  );
}

/** Static steps, no timers or progress: the fixture runs nothing. */
function Lifecycle({
  sent,
  status,
  result,
}: {
  sent: SimulationConfiguration | null;
  status: "idle" | "pending" | "success" | "error";
  result: SimulationResult | null | undefined;
}) {
  if (!sent) return <p className="p-3 text-xs text-fg-muted">No configuration sent yet.</p>;
  const outcome =
    status === "pending" ? (
      "Waiting for the fixture."
    ) : status === "error" ? (
      "The request failed."
    ) : result ? (
      <>
        Synthetic result: scenario <span className="font-mono">{result.scenario_id}</span>, dataset{" "}
        <span className="font-mono">{result.dataset_id}</span>, {result.event_count} events (as supplied).
      </>
    ) : (
      <>
        <Missing /> The fixture has no result for this configuration.
      </>
    );
  return (
    <ol className="space-y-2 p-3 text-xs" aria-label="Request steps">
      <li>
        <p className="text-fg">1. Configuration checked</p>
        <p className="font-mono text-fg-muted">
          scenario_id {sent.scenario_id} · seed {sent.seed} · event_count {sent.event_count}
        </p>
      </li>
      <li>
        <p className="text-fg">2. Handled by the synthetic fixture</p>
        <p className="text-fg-muted">
          No backend job was started, so there is no job ID or status. Only the live API starts a run.
        </p>
      </li>
      <li>
        <p className="text-fg">3. Result</p>
        <p className="text-fg-muted">{outcome}</p>
      </li>
    </ol>
  );
}

function DatasetNote({ result, loadedDataset, dataset }: { result: SimulationResult | null | undefined; loadedDataset: string | null; dataset: string | null }) {
  if (dataset) return <>Replaying dataset {dataset} (synthetic). These controls drive the same replay as the bottom bar.</>;
  if (result === undefined) return <>Request a simulation first. Replay and evaluation use the dataset its result names.</>;
  if (result === null) return <>Unavailable: the request has no result, so there is no dataset to replay.</>;
  return (
    <>
      Unavailable: the result names dataset {result.dataset_id}, which is not the one loaded ({loadedDataset ?? "none"}).
    </>
  );
}

function RevealToggle({ checked, disabled, onChange }: { checked: boolean; disabled: boolean; onChange: (on: boolean) => void }) {
  const id = useId();
  return (
    <div className="rounded border border-border p-2">
      <label className="flex items-center gap-2 text-fg">
        <input type="checkbox" role="switch" checked={checked} disabled={disabled} aria-describedby={`${id}-note`} onChange={(e) => onChange(e.target.checked)} />
        {REVEAL}
      </label>
      <p id={`${id}-note`} className="mt-1 text-fg-muted">
        Ground truth is withheld from every detection view. It can be shown here only after detection output is captured, and it is hidden
        again when the case or dataset changes, when output is captured again, or when you leave the Lab.
      </p>
    </div>
  );
}

function CaptureLists({ capture }: { capture: DetectionCapture }) {
  return (
    <section aria-label="Captured detection output" className="space-y-1">
      <h3 className="font-bold text-fg">Captured detection output</h3>
      <p className="text-fg-muted">
        Rings: {capture.ringIds.length ? capture.ringIds.join(", ") : "none on the snapshot reached"}. Evidence transfers:{" "}
        {capture.transactionIds.length ? capture.transactionIds.join(", ") : "none from runs reached"}.
      </p>
    </section>
  );
}

/** Mounted only while revealed. Dropping it drops the ground truth from the cache. */
function GroundTruthComparison({ scenarioId, capture }: { scenarioId: string; capture: DetectionCapture }) {
  const qc = useQueryClient();
  const truth = useQuery(groundTruthQuery(scenarioId));
  useEffect(() => () => qc.removeQueries({ queryKey: qk.groundTruth(scenarioId) }), [qc, scenarioId]);

  if (truth.isError) return <ErrorState what="ground truth" onRetry={() => void truth.refetch()} error={truth.error} />;
  if (truth.isLoading) return <LoadingState label="Loading ground truth…" />;
  if (!truth.data) return <p><Missing /> No ground truth for scenario {scenarioId}.</p>;
  return (
    <section aria-label="Evaluation comparison" className="space-y-3 rounded border border-dashed border-simulated p-2">
      <div className="flex flex-wrap items-center gap-2">
        <ProvenanceBadge kind="synthetic">Ground truth · synthetic · evaluation mode only</ProvenanceBadge>
        <span className="text-fg-muted">
          Side by side, with a marker when an ID is also in the other list. No precision, recall or score is worked out here.
        </span>
      </div>
      <Compare title="Rings" detected={capture.ringIds} truth={truth.data.ring_ids} />
      <Compare title="Transfers" detected={capture.transactionIds} truth={truth.data.transaction_ids} />
    </section>
  );
}

function Compare({ title, detected, truth }: { title: string; detected: string[]; truth: string[] }) {
  return (
    <div>
      <h3 className="mb-1 font-bold text-fg">{title}</h3>
      <div className="grid grid-cols-2 gap-3">
        <IdList label={`${title}: captured detection output`} ids={detected} other={new Set(truth)} empty="None captured." />
        <IdList label={`${title}: ground truth`} ids={truth} other={new Set(detected)} empty="None in the ground truth." />
      </div>
    </div>
  );
}

function IdList({ label, ids, other, empty }: { label: string; ids: string[]; other: ReadonlySet<string>; empty: string }) {
  return (
    <div>
      <p className="mb-0.5 text-fg-muted">{label.split(": ")[1]}</p>
      {ids.length === 0 ? (
        <p className="text-fg-muted">{empty}</p>
      ) : (
        <ul aria-label={label} className="space-y-0.5">
          {[...ids].sort().map((id) => (
            <li key={id} className="flex justify-between gap-2 border-t border-border py-0.5">
              <span className="font-mono">{id}</span>
              <span className={other.has(id) ? "text-fg" : "text-fg-muted"}>{other.has(id) ? "also in the other list" : "only in this list"}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
