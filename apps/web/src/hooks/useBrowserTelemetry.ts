/**
 * Measures this browser, once a second, while the view that asks is open and
 * the tab is visible: frame rate (requestAnimationFrame), long-task time
 * (PerformanceObserver "longtask", Chromium only), JS heap (performance.memory,
 * Chromium only), the replay display buffer's size and the events applied per
 * second. It only READS the replay
 * store. Closing the view or hiding the tab stops the frame loop, the observer
 * and the timer; showing the tab again starts them afresh.
 */
import { useEffect, useState } from "react";
import { usePlayback } from "@/stores/playback";

export interface TelemetrySample {
  /** Wall-clock time of the sample, ms. */
  t: number;
  /** Frames drawn per second over the last interval. */
  fps: number;
  /** Long-task time in the last interval, ms. Null where long tasks cannot be observed. */
  longTaskMs: number | null;
  /** Used JS heap, MB. Null where the browser does not report it. */
  heapMb: number | null;
  /** Events in the replay display buffer. */
  buffer: number;
  /** Replay events this browser applied in the last full second. */
  applied: number;
}

export interface BrowserTelemetry {
  samples: TelemetrySample[];
  longTasks: boolean;
  memory: boolean;
  /** False while the tab is hidden. */
  sampling: boolean;
}

export const SAMPLE_MS = 1000;
export const WINDOW_SAMPLES = 120;

export const supportsLongTasks = () => typeof PerformanceObserver !== "undefined" && (PerformanceObserver.supportedEntryTypes ?? []).includes("longtask");

function heapMb(): number | null {
  const mem = (performance as Performance & { memory?: { usedJSHeapSize?: number } }).memory;
  return typeof mem?.usedJSHeapSize === "number" ? Math.round(mem.usedJSHeapSize / 1_048_576) : null;
}

export function useBrowserTelemetry(): BrowserTelemetry {
  const [samples, setSamples] = useState<TelemetrySample[]>([]);
  const [sampling, setSampling] = useState(false);
  const [support] = useState(() => ({ longTasks: supportsLongTasks(), memory: heapMb() !== null }));

  useEffect(() => {
    let raf = 0;
    let timer: ReturnType<typeof setInterval> | null = null;
    let observer: PerformanceObserver | null = null;
    let frames = 0;
    let blocked = 0;
    let since = 0;

    const frame = () => {
      frames++;
      raf = requestAnimationFrame(frame);
    };
    const sample = () => {
      const now = performance.now();
      const elapsed = now - since;
      since = now;
      const replay = usePlayback.getState();
      const next: TelemetrySample = {
        t: Date.now(),
        fps: elapsed > 0 ? Math.round((frames * 1000) / elapsed) : 0,
        longTaskMs: support.longTasks ? Math.round(blocked) : null,
        heapMb: support.memory ? heapMb() : null,
        buffer: replay.events.length,
        applied: replay.arrivals.find((a) => a.second === Math.floor(Date.now() / 1000) - 1)?.count ?? 0,
      };
      frames = 0;
      blocked = 0;
      setSamples((prev) => [...prev, next].slice(-WINDOW_SAMPLES));
    };
    const start = () => {
      if (timer) return;
      frames = 0;
      blocked = 0;
      since = performance.now();
      raf = requestAnimationFrame(frame);
      if (support.longTasks) {
        observer = new PerformanceObserver((list) => {
          for (const e of list.getEntries()) blocked += e.duration;
        });
        observer.observe({ type: "longtask" });
      }
      timer = setInterval(sample, SAMPLE_MS);
      setSampling(true);
    };
    const stop = () => {
      cancelAnimationFrame(raf);
      raf = 0;
      observer?.disconnect();
      observer = null;
      if (timer) clearInterval(timer);
      timer = null;
    };
    const onVisibility = () => {
      if (document.hidden) {
        stop();
        setSampling(false);
      } else start();
    };

    document.addEventListener("visibilitychange", onVisibility);
    if (!document.hidden) start();
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      stop();
    };
  }, [support]);

  return { samples, sampling, ...support };
}
