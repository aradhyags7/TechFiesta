/**
 * Shell: left nav · top command bar · main canvas · context inspector · bottom strip.
 * Route changes keep the investigation store intact (persistent context).
 * Below 1280px the nav and inspector become drawers.
 */
import { Suspense, useLayoutEffect, useRef, useState } from "react";
import { Outlet, useNavigate } from "react-router";
import { Menu, Moon, PanelRight, Play, Sun, Wifi, WifiOff } from "lucide-react";
import { caseSearch } from "@/app/deepLink";
import type { ShortcutId } from "@/app/shortcuts";
import { useCaseDeepLink } from "@/app/useCaseDeepLink";
import { useInvestigation } from "@/stores/investigation";
import { showsPause, usePlayback } from "@/stores/playback";
import { useTheme } from "@/stores/theme";
import { useTour } from "@/stores/tour";
import { GuidedTour } from "@/features/tour/GuidedTour";
import { streamLabel, useStreamState } from "@/hooks/useStreamState";
import { useCaseAtCursor } from "@/hooks/useCaseAtCursor";
import { useScenario } from "@/api/queries";
import { useSourceLabel, useSourceMode } from "@/api/client";
import { isApiProblem, isUnavailable } from "@/api/http";
import { SourceSwitch } from "@/components/controls/SourceSwitch";
import { NARROW, useMediaQuery } from "@/hooks/useMediaQuery";
import { useShortcuts } from "@/hooks/useShortcuts";
import { ContextInspector } from "@/components/panels/ContextInspector";
import { NavPanel } from "@/components/panels/NavPanel";
import { PlaybackBar } from "@/components/controls/PlaybackBar";
import { ShortcutHelp } from "@/components/dialogs/ShortcutHelp";
import { LoadingState, ProvenanceBadge } from "@/components/feedback/Provenance";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";

export function WorkstationLayout() {
  const { caseId, inspectorOpen, setInspectorOpen } = useInvestigation();
  const { ringId, snapshotId, runId } = useCaseAtCursor();
  const scenario = useScenario().data;
  const mode = useSourceMode();
  const sourceLabel = useSourceLabel();
  const navigate = useNavigate();
  const isNarrow = useMediaQuery(NARROW);
  const link = useCaseDeepLink();
  const [navOpen, setNavOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const stream = useStreamState();
  const inspectorToggle = useRef<HTMLButtonElement>(null);

  // Drawers start closed. Widening the window puts the inspector back as it was.
  useLayoutEffect(() => {
    if (!isNarrow) return;
    const before = useInvestigation.getState().inspectorOpen;
    setInspectorOpen(false);
    return () => {
      setInspectorOpen(before);
      setNavOpen(false);
    };
  }, [isNarrow, setInspectorOpen]);

  const closeInspector = () => {
    setInspectorOpen(false);
    inspectorToggle.current?.focus();
  };

  useShortcuts((id: ShortcutId) => {
    const search = caseSearch(link.linkCaseId);
    switch (id) {
      case "command-center":
        return void navigate({ pathname: "/command-center", search });
      case "explorer":
        return void navigate({ pathname: "/explorer", search });
      case "toggle-inspector":
        return setInspectorOpen(!inspectorOpen);
      case "toggle-play": {
        const { status, play, pause } = usePlayback.getState();
        if (showsPause(status)) pause();
        else if (status !== "ended") play(); // same rule as the disabled Play button
        return;
      }
      case "help":
        return setHelpOpen(true);
    }
  });

  return (
    <div className="flex h-full flex-col">
      {/* First stop for keyboard users: past the top bar and the view list. */}
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:border focus:border-accent focus:bg-surface focus:px-3 focus:py-1.5 focus:text-sm focus:text-fg"
      >
        Skip to main content
      </a>
      <header className="flex h-12 shrink-0 items-center gap-1.5 border-b border-border bg-surface px-3 xl:gap-4 xl:px-4">
        {isNarrow && (
          <Sheet open={navOpen} onOpenChange={setNavOpen}>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon" aria-label="Open navigation" className="-ml-2"><Menu /></Button>
            </SheetTrigger>
            <SheetContent side="left" className="w-64 gap-0" aria-describedby={undefined}>
              <SheetTitle className="border-b border-border px-4 py-3 text-sm">Views</SheetTitle>
              <NavPanel caseId={link.linkCaseId} onNavigate={() => setNavOpen(false)} className="min-h-0 flex-1" />
              {/* The top bar has no room for it below 1280px. */}
              <div className="border-t border-border p-2">
                <DemoButton withLabel onStart={() => setNavOpen(false)} />
                <ThemeToggle withLabel />
              </div>
            </SheetContent>
          </Sheet>
        )}
        <span className="font-mono text-sm font-bold tracking-[0.3em] text-accent">STRATUM</span>
        <span className="hidden text-xs text-fg-muted 2xl:inline">Investigation Workstation</span>
        <div className="flex items-center gap-2 whitespace-nowrap text-xs xl:ml-4">
          <SourceSwitch />
          {mode === "fixture" && <ProvenanceBadge kind="synthetic">{sourceLabel}</ProvenanceBadge>}
          {scenario?.synthetic && <ProvenanceBadge kind="synthetic">Scenario {scenario.scenario_id}</ProvenanceBadge>}
        </div>
        <div className="ml-auto flex items-center gap-1.5 whitespace-nowrap font-mono text-xs text-fg-muted xl:gap-4">
          {!isNarrow && <DemoButton />}
          <span>case: <span className="text-fg">{caseId ?? "—"}</span></span>
          <span>snapshot: <span className="text-fg">{snapshotId ?? (ringId ? "Unavailable" : "latest")}</span></span>
          <span>run: <span className="text-fg">{runId ?? (caseId ? "Unavailable" : "—")}</span></span>
          <span className="flex items-center gap-1" title="Connection status">
            {stream === "disconnected" ? <WifiOff className="size-3.5 text-review" /> : <Wifi className="size-3.5" />} {streamLabel[stream]}
          </span>
          <div className="flex items-center">
            <ShortcutHelp open={helpOpen} onOpenChange={setHelpOpen} />
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  ref={inspectorToggle}
                  variant="ghost"
                  size="icon"
                  aria-label="Toggle inspector"
                  aria-expanded={inspectorOpen}
                  className={inspectorOpen ? "text-accent" : undefined}
                  onClick={() => setInspectorOpen(!inspectorOpen)}
                >
                  <PanelRight />
                </Button>
              </TooltipTrigger>
              <TooltipContent>{inspectorOpen ? "Hide" : "Show"} inspector (i)</TooltipContent>
            </Tooltip>
            {!isNarrow && <ThemeToggle />}
          </div>
        </div>
      </header>

      {link.status !== "idle" && <DeepLinkNotice link={link} />}

      <div className="flex min-h-0 flex-1">
        {!isNarrow && <NavPanel caseId={link.linkCaseId} className="w-56 border-r border-border" />}

        <main id="main" tabIndex={-1} className="canvas-grid min-w-0 flex-1 overflow-hidden outline-none">
          {link.status === "opening" && !caseId ? <LoadingState label="Loading case…" /> : (
            // Keyed on the source: a switch remounts the view, so nothing it kept survives.
            <Suspense key={mode} fallback={<LoadingState label="Loading view…" />}><Outlet /></Suspense>
          )}
        </main>

        {!isNarrow && inspectorOpen && <ContextInspector onClose={closeInspector} className="w-80 border-l border-border" />}
      </div>

      {isNarrow && (
        // Non-modal and between the top and bottom bars, so the graph and replay stay usable.
        <Sheet modal={false} open={inspectorOpen} onOpenChange={setInspectorOpen}>
          <SheetContent
            showCloseButton={false}
            aria-describedby={undefined}
            className="top-12 bottom-12 h-auto w-80 gap-0"
            onOpenAutoFocus={(e) => e.preventDefault()}
            onInteractOutside={(e) => e.preventDefault()}
            onCloseAutoFocus={(e) => {
              e.preventDefault();
              // Escape can close it with focus inside; never leave focus nowhere.
              if (document.activeElement === document.body) inspectorToggle.current?.focus();
            }}
          >
            <ContextInspector
              onClose={closeInspector}
              className="w-full"
              title={<SheetTitle className="text-xs uppercase tracking-wider text-fg-muted">Inspector</SheetTitle>}
            />
          </SheetContent>
        </Sheet>
      )}

      <PlaybackBar />
      <GuidedTour />
    </div>
  );
}

/** Starts the guided demo of every view. */
function DemoButton({ withLabel = false, onStart }: { withLabel?: boolean; onStart?: () => void }) {
  const start = useTour((s) => s.start);
  const run = () => {
    onStart?.();
    start();
  };
  if (withLabel) {
    return (
      <Button variant="ghost" className="w-full justify-start" onClick={run}>
        <Play /> Start the guided demo
      </Button>
    );
  }
  return (
    <Button variant="outline" size="sm" className="border-accent/60 font-bold tracking-wider text-accent uppercase" onClick={run}>
      <Play /> Demo
    </Button>
  );
}

function DeepLinkNotice({ link }: { link: ReturnType<typeof useCaseDeepLink> }) {
  if (link.status === "opening") {
    return <p role="status" className="sr-only">Opening case {link.requestedId}</p>;
  }
  return (
    <div role="alert" className="flex shrink-0 items-center gap-3 border-b border-review/40 bg-review/10 px-4 py-2 text-sm">
      <span className="min-w-0 flex-1 truncate">
        {link.status === "not-found" ? (
          <><strong>Case not found:</strong> <span className="font-mono">{link.requestedId}</span>. Nothing was opened.</>
        ) : (
          <>
            <strong>Couldn't load case</strong> <span className="font-mono">{link.requestedId}</span>.
            {(isApiProblem(link.error) || isUnavailable(link.error)) && <span className="ml-2 font-mono text-xs text-fg-muted">{link.error.message}</span>}
          </>
        )}
      </span>
      {link.status === "error" && <Button size="sm" variant="outline" onClick={link.retry}>Try again</Button>}
      <Button size="sm" variant="ghost" onClick={link.dismiss}>Dismiss</Button>
    </div>
  );
}

/** Switches between the light and dark theme. The choice is remembered on this device. */
function ThemeToggle({ withLabel = false }: { withLabel?: boolean }) {
  const theme = useTheme((s) => s.theme);
  const toggle = useTheme((s) => s.toggle);
  const next = theme === "light" ? "dark" : "light";
  const icon = theme === "light" ? <Moon /> : <Sun />;
  if (withLabel) {
    return (
      <Button variant="ghost" className="w-full justify-start" onClick={toggle}>
        {icon} Switch to {next} theme
      </Button>
    );
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={`Switch to ${next} theme`} onClick={toggle}>
          {icon}
        </Button>
      </TooltipTrigger>
      <TooltipContent>Switch to {next} theme</TooltipContent>
    </Tooltip>
  );
}
