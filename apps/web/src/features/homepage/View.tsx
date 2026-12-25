/**
 * / (formerly /welcome): the STRATUM homepage, direction "Survey". Outside the workstation: it
 * reads the synthetic demo fixture through ./data and writes to no store. The text,
 * the account card and the still image work without WebGL; the 3D scene loads after
 * the first text is on screen.
 */
import { Component, lazy, Suspense, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import "@fontsource/sofia-sans/400.css";
import "@fontsource/sofia-sans/500.css";
import "@fontsource/sofia-sans/600.css";
import "@fontsource/sofia-sans-extra-condensed/700.css";
import "./homepage.css";
import { PLAN } from "./content";
import { AccountCard } from "./sections/AccountCard";
import { BreakGround, Chapters, Hero, Inquiry, Instruments, Nav, type Focus } from "./sections/Sections";
import type { PageMetrics } from "./scene/motion";

const Stage = lazy(() => import("./scene/Stage"));

/** True when this browser can give the page a WebGL context. */
function canUseWebGL(): boolean {
  try {
    const c = document.createElement("canvas");
    const gl = c.getContext("webgl2") ?? c.getContext("webgl");
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
    return !!gl;
  } catch {
    return false;
  }
}

class StageBoundary extends Component<{ onFail: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(err: unknown) {
    console.warn("3D scene unavailable, showing the still image.", err);
    this.props.onFail();
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

type SceneState = "still" | "loading" | "live" | "failed";

export function HomepageView() {
  const root = useRef<HTMLDivElement>(null);
  const chapters = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLElement>(null);
  const [focus, setFocusState] = useState<Focus>("");
  const [selected, setSelected] = useState<string | null>(null);
  const [scene, setScene] = useState<SceneState>("still");
  const [active, setActive] = useState(true);
  const focusScroll = useRef(0);

  const setFocus = useCallback((f: Focus) => {
    focusScroll.current = window.scrollY;
    setFocusState(f);
    setSelected(null);
  }, []);
  const choose = useCallback((id: string) => {
    const bg = /^g(\d+)-/.exec(id);
    focusScroll.current = window.scrollY;
    setFocusState(PLAN[id] ? PLAN[id][2] : bg ? (`g${bg[1]}` as Focus) : "");
    setSelected(id);
  }, []);
  const back = useCallback(() => setFocus(""), [setFocus]);

  const metrics = useCallback((): PageMetrics => {
    const first = chapters.current?.firstElementChild as HTMLElement | null;
    return {
      scrollY: window.scrollY,
      vh: window.innerHeight,
      chaptersTop: chapters.current?.offsetTop ?? 0,
      chapterHeight: first?.offsetHeight || window.innerHeight * 1.35,
      endTop: end.current?.getBoundingClientRect().top ?? Infinity,
    };
  }, []);

  /** The page's falloff follows the scene colour; the text colour switches at the midpoint. */
  const onLight = useCallback((night: number, sceneColour: string) => {
    const el = root.current;
    if (!el) return;
    el.style.setProperty("--scene", sceneColour);
    el.classList.toggle("dusk", night > 0.5);
  }, []);

  // Load the 3D code once the first text has painted.
  useEffect(() => {
    if (!canUseWebGL()) {
      setScene("failed");
      return;
    }
    const id = window.setTimeout(() => setScene((s) => (s === "still" ? "loading" : s)), 0);
    return () => window.clearTimeout(id);
  }, []);

  // The fallback stays in daylight.
  useEffect(() => {
    if (scene !== "live" && root.current) {
      root.current.style.removeProperty("--scene");
      root.current.classList.remove("dusk");
    }
  }, [scene]);

  // Render only while the scene can be seen and the tab is visible; leave a focus when the reader scrolls well away.
  useEffect(() => {
    const check = () => {
      const vh = window.innerHeight;
      // The small STRATUM in the navigation fades in once the headline has scrolled away.
      const title = document.getElementById("sh-title")?.getBoundingClientRect().bottom ?? 0;
      root.current?.classList.toggle("past-hero", title < 72);
      // Over a solid section, the navigation takes that section's colours.
      const under = (id: string) => {
        const r = document.getElementById(id)?.getBoundingClientRect();
        return !!r && r.top <= 40 && r.bottom > 40;
      };
      root.current?.classList.toggle("nav-dark", under("sh-method"));
      root.current?.classList.toggle("nav-light", under("sh-instruments"));
      const method = document.getElementById("sh-method")?.getBoundingClientRect().top ?? 1;
      const endTop = end.current?.getBoundingClientRect().top ?? 0;
      setActive(!document.hidden && (method > 0 || endTop < vh));
      if (Math.abs(window.scrollY - focusScroll.current) > vh * 0.55) {
        setFocusState((f) => (f ? "" : f));
        setSelected((s) => (s ? null : s));
      }
    };
    check();
    window.addEventListener("scroll", check, { passive: true });
    window.addEventListener("resize", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      window.removeEventListener("scroll", check);
      window.removeEventListener("resize", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") back();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [back]);

  useEffect(() => {
    const title = document.title;
    document.title = "STRATUM · Read the ground";
    return () => {
      document.title = title;
    };
  }, []);

  const fail = useCallback(() => setScene("failed"), []);
  const live = useCallback(() => setScene("live"), []);

  return (
    <div ref={root} className="stratum-home" data-scene={scene === "live" ? "live" : "still"}>
      <div className={`sh-stage${scene === "live" ? " live" : ""}`} aria-hidden="true">
        <div className="sh-still" />
        {(scene === "loading" || scene === "live") && (
          <StageBoundary onFail={fail}>
            <Suspense fallback={null}>
              <Stage
                active={active}
                focus={focus}
                selected={selected}
                metrics={metrics}
                onPick={(id) => (id ? choose(id) : selected && back())}
                onLive={live}
                onFail={fail}
                onLight={onLight}
              />
            </Suspense>
          </StageBoundary>
        )}
      </div>
      <main className="sh-site">
        <Nav />
        <Hero />
        <Chapters ref={chapters} focus={focus} selected={selected} onFocus={setFocus} onChoose={choose} />
        <Inquiry />
        <Instruments />
        <BreakGround ref={end} />
      </main>
      {selected && <AccountCard id={selected} onBack={back} />}
      <div id="sh-tip" className="sh-tip" hidden />
    </div>
  );
}
