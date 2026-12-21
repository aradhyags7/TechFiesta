/**
 * Shell: left nav · top command bar · main canvas · context inspector · bottom strip.
 * Route changes keep the investigation store intact (persistent context).
 */
import { NavLink, Outlet } from "react-router";
import { PanelRight, Wifi } from "lucide-react";
import { NAV } from "@/app/navigation";
import { useInvestigation } from "@/stores/investigation";
import { useScenario } from "@/api/queries";
import { getSource } from "@/api/client";
import { ContextInspector } from "@/components/panels/ContextInspector";
import { PlaybackBar } from "@/components/controls/PlaybackBar";
import { ProvenanceBadge } from "@/components/feedback/Provenance";
import { Button } from "@/components/ui/button";
import { cn } from "@/utils/cn";

export function WorkstationLayout() {
  const { caseId, snapshotId, runId, inspectorOpen, setInspectorOpen } = useInvestigation();
  const scenario = useScenario().data;
  const source = getSource();

  return (
    <div className="flex h-full flex-col">
      <header className="flex h-12 shrink-0 items-center gap-4 border-b border-border bg-surface px-4">
        <span className="font-mono text-sm font-bold tracking-[0.3em] text-accent">STRATUM</span>
        <span className="text-xs text-fg-muted">Investigation Workstation</span>
        <div className="ml-4 flex items-center gap-2 text-xs">
          {source.mode === "fixture" && <ProvenanceBadge kind="synthetic">{source.label}</ProvenanceBadge>}
          {scenario?.synthetic && <ProvenanceBadge kind="synthetic">Scenario {scenario.scenario_id}</ProvenanceBadge>}
        </div>
        <div className="ml-auto flex items-center gap-4 font-mono text-xs text-fg-muted">
          <span>case: <span className="text-fg">{caseId ?? "—"}</span></span>
          <span>snapshot: <span className="text-fg">{snapshotId ?? "latest"}</span></span>
          <span>run: <span className="text-fg">{runId ?? "—"}</span></span>
          <span className="flex items-center gap-1" title="Connection status">
            <Wifi className="size-3.5" /> {source.mode === "fixture" ? "offline (fixture)" : "connected"}
          </span>
          {!inspectorOpen && (
            <Button variant="ghost" size="icon" aria-label="Open inspector" onClick={() => setInspectorOpen(true)}>
              <PanelRight />
            </Button>
          )}
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <nav className="w-56 shrink-0 overflow-y-auto border-r border-border bg-surface py-2" aria-label="Workstation views">
          {NAV.map((g) => (
            <div key={g.group} className="mb-3">
              <p className="px-4 pb-1 text-[10px] font-semibold uppercase tracking-widest text-fg-muted">{g.group}</p>
              {g.items.map((item) => (
                <NavLink
                  key={item.path}
                  to={item.path}
                  end={item.path === "/"}
                  className={({ isActive }) =>
                    cn(
                      "mx-2 flex items-center gap-2 rounded-md px-2 py-1.5 text-sm",
                      isActive ? "bg-accent/10 text-accent" : "text-fg-muted hover:bg-surface-2 hover:text-fg",
                    )
                  }
                >
                  <item.icon className="size-4" />
                  <span className="flex-1">{item.label}</span>
                  {item.priority === "P1" && <span className="text-[9px] text-fg-muted">P1</span>}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <main className="bg-grid min-w-0 flex-1 overflow-hidden">
          <Outlet />
        </main>

        {inspectorOpen && <ContextInspector />}
      </div>

      <PlaybackBar />
    </div>
  );
}
