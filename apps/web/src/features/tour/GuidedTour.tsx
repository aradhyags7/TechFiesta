/**
 * The guided demo. Opens each step's view (keeping the open case, or opening the
 * first one in the queue), finds the part the step is about and highlights it:
 * the rest of the screen is dimmed and the part gets a ring in the accent colour.
 *
 * Each step runs for STEP_MS while the bar slides to its end, then the next one
 * opens; the pause button (or moving a step by hand) stops or restarts the clock.
 * A click anywhere outside the card ends the tour and leaves you on that screen.
 * Arrow keys move between steps; Escape ends the tour. Nothing in the views
 * changes: the tour only navigates and draws on top.
 */
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useLocation, useNavigate } from "react-router";
import { ArrowLeft, ArrowRight, Pause, Play } from "lucide-react";
import { caseSearch } from "@/app/deepLink";
import { useCases } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { useInvestigation } from "@/stores/investigation";
import { useTokens } from "@/stores/theme";
import { useTour } from "@/stores/tour";
import { TOUR_STEPS, type TourTarget } from "./steps";

/** How long a step waits for its view to load before it highlights the main view instead. */
const FIND_TIMEOUT_MS = 5000;
/** How long each step shows before the next one opens. */
export const STEP_MS = 8000;
const PAD = 6;

function find(target: TourTarget): Element | null {
  if ("sel" in target) return document.querySelector(target.sel);
  for (const h of document.querySelectorAll("section > header > h2")) {
    const text = h.textContent?.trim() ?? "";
    if (typeof target.panel === "string" ? text.startsWith(target.panel) : target.panel.test(text)) return h.closest("section");
  }
  return null;
}

interface Box { top: number; left: number; width: number; height: number }
const same = (a: Box | null, b: Box | null) =>
  a === b || (!!a && !!b && a.top === b.top && a.left === b.left && a.width === b.width && a.height === b.height);

export function GuidedTour() {
  const index = useTour((s) => s.index);
  if (index === null) return null;
  return <Tour index={index} />;
}

function Tour({ index }: { index: number }) {
  const { go, stop } = useTour();
  const step = TOUR_STEPS[index]!;
  const last = index === TOUR_STEPS.length - 1;
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const openCaseId = useInvestigation((s) => s.caseId);
  const firstCaseId = useCases().data?.[0]?.case_id ?? null;
  const caseId = openCaseId ?? firstCaseId;
  const [box, setBox] = useState<Box | null>(null);
  const [paused, setPaused] = useState(false);
  const bar = useRef<HTMLDivElement>(null);
  const { color } = useTokens();
  const next = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef<Element | null>(null);

  // Remember where focus was, and give it back when the tour ends.
  useEffect(() => {
    returnFocus.current = document.activeElement;
    return () => (returnFocus.current as HTMLElement | null)?.focus?.();
  }, []);

  // Open the step's view, with the case.
  useEffect(() => {
    if (pathname !== step.route) navigate({ pathname: step.route, search: caseSearch(caseId) });
  }, [step.route, pathname, caseId, navigate]);

  // Find the part to highlight, then follow it as the page lays out, scrolls or resizes.
  useLayoutEffect(() => {
    setBox(null);
    if (!step.targets) return;
    const started = performance.now();
    let el: Element | null = null;
    let frame = 0;
    const tick = () => {
      // Every frame, so the first-listed target wins as soon as its view has loaded.
      let found: Element | null = null;
      for (const t of step.targets!) if ((found = find(t))) break;
      if (!found && performance.now() - started > FIND_TIMEOUT_MS) found = document.querySelector("main#main");
      if (found !== el) {
        el = found;
        el?.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
      if (el) {
        const r = el.getBoundingClientRect();
        const b = { top: Math.round(r.top), left: Math.round(r.left), width: Math.round(r.width), height: Math.round(r.height) };
        setBox((prev) => (same(prev, b) ? prev : b));
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [step]);

  useEffect(() => next.current?.focus(), [index]);

  // The step clock: the bar slides to its end over STEP_MS, then the next step opens.
  // Counted from frame to frame, so it also stops while the tab is hidden.
  useEffect(() => {
    if (paused) return;
    let elapsed = Number(bar.current?.dataset.elapsed ?? 0);
    let previous = performance.now();
    let frame = requestAnimationFrame(function tick(now) {
      elapsed += Math.min(100, now - previous);
      previous = now;
      if (bar.current) {
        bar.current.style.width = `${Math.min(100, (elapsed / STEP_MS) * 100)}%`;
        bar.current.dataset.elapsed = String(elapsed);
      }
      if (elapsed >= STEP_MS) return last ? stop() : go(index + 1);
      frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [index, paused, last, go, stop]);

  // Arrow keys and Escape, ahead of the workstation's own shortcuts.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") stop();
      else if (e.key === "ArrowRight") (last ? stop() : go(index + 1));
      else if (e.key === "ArrowLeft" && index > 0) go(index - 1);
      else return;
      e.preventDefault();
      e.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [index, last, go, stop]);

  const viewportHeight = typeof window === "undefined" ? 0 : window.innerHeight;
  const cardAtTop = !!box && box.top + box.height / 2 > viewportHeight / 2 && box.height < viewportHeight * 0.75;

  return createPortal(
    <div className="fixed inset-0 z-[60]" data-testid="guided-tour">
      {/* Click anywhere to take over: the tour ends and leaves you here. */}
      <div className="absolute inset-0" onClick={stop} aria-hidden="true" />
      {box ? (
        <div
          className="pointer-events-none absolute rounded-lg ring-2 ring-accent transition-all duration-300 motion-reduce:transition-none"
          style={{
            top: box.top - PAD,
            left: box.left - PAD,
            width: box.width + PAD * 2,
            height: box.height + PAD * 2,
            boxShadow: "0 0 0 9999px rgb(0 0 0 / 0.55)",
          }}
          data-tour-highlight
          aria-hidden="true"
        />
      ) : (
        <div className="pointer-events-none absolute inset-0 bg-black/55" aria-hidden="true" />
      )}
      <div
        role="dialog"
        aria-label="Guided tour"
        className={`absolute left-1/2 w-[min(40rem,calc(100vw-2rem))] -translate-x-1/2 rounded-lg border border-accent/60 bg-surface p-4 text-fg shadow-2xl ${cardAtTop ? "top-16" : "bottom-16"}`}
      >
        <div className="flex gap-4">
          <div className="min-w-0 flex-1" aria-live="polite" aria-atomic="true">
            <p className="text-xs font-bold tracking-wider text-accent uppercase">
              Step {index + 1} of {TOUR_STEPS.length} · {step.section}
            </p>
            <h2 className="mt-1 text-base font-bold">{step.title}</h2>
            <p className="mt-1 text-sm leading-relaxed">{step.body}</p>
          </div>
          <div className="flex shrink-0 flex-col items-end gap-2">
            <Button variant="outline" size="sm" onClick={stop}>Exit tour</Button>
            <div className="flex gap-1">
              <Button variant="outline" size="icon" aria-label={paused ? "Resume the tour" : "Pause the tour"} aria-pressed={paused} onClick={() => setPaused(!paused)}>
                {paused ? <Play /> : <Pause />}
              </Button>
              <Button variant="outline" size="icon" aria-label="Previous step" disabled={index === 0} onClick={() => go(index - 1)}><ArrowLeft /></Button>
              <Button ref={next} variant="outline" size="icon" aria-label={last ? "Finish the tour" : "Next step"} onClick={() => (last ? stop() : go(index + 1))}><ArrowRight /></Button>
            </div>
          </div>
        </div>
        {/* Keyed on the step, so each step's bar starts empty. */}
        <div key={index} className="mt-3 h-1 rounded-full bg-border" aria-hidden="true">
          <div
            ref={bar}
            data-tour-bar
            className="h-full w-0 rounded-full"
            style={{ background: color.accent, boxShadow: `0 0 4px ${color.accent}, 0 0 10px ${color.accent}, 0 0 20px ${color.accent}` }}
          />
        </div>
        <p className="mt-2 text-xs text-fg-muted">
          Each step moves on after {STEP_MS / 1000} seconds{paused ? " (paused)" : ""}. Click anywhere outside this card to take over: the tour stops and leaves you on this screen.
        </p>
      </div>
    </div>,
    document.body,
  );
}
