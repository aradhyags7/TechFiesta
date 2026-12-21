import { NavLink } from "react-router";
import { caseSearch } from "@/app/deepLink";
import { NAV } from "@/app/navigation";
import { cn } from "@/utils/cn";

/** View links. Each keeps the open case in the URL. */
export function NavPanel({ caseId, onNavigate, className }: { caseId: string | null; onNavigate?: () => void; className?: string }) {
  const search = caseSearch(caseId);
  return (
    <nav className={cn("shrink-0 overflow-y-auto bg-surface py-2", className)} aria-label="Workstation views">
      {NAV.map((g) => (
        <div key={g.group} className="mb-3">
          <p className="px-4 pb-1 text-[10px] font-semibold uppercase tracking-widest text-fg-muted">{g.group}</p>
          {g.items.map((item) => (
            <NavLink
              key={item.path}
              to={{ pathname: item.path, search }}
              end={item.path === "/"}
              onClick={onNavigate}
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
  );
}
