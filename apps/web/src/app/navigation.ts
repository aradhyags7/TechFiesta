import {
  Activity, BarChart3, Clock, Dna, FileText, FlaskConical, GitBranch, LayoutDashboard,
  Network, Orbit, ScanSearch, Shield, Sparkles, Split, UserSearch, Gauge,
} from "lucide-react";

export interface NavItem {
  path: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  priority: "P0" | "P1";
  milestone: string;
}

export const NAV: { group: string; items: NavItem[] }[] = [
  {
    group: "Operate",
    items: [
      { path: "/command-center", label: "Command Center", icon: LayoutDashboard, priority: "P0", milestone: "M2" },
      { path: "/live", label: "Live Intelligence", icon: Activity, priority: "P0", milestone: "M2" },
      { path: "/lab", label: "Stratum Lab", icon: FlaskConical, priority: "P0", milestone: "M6" },
    ],
  },
  {
    group: "Investigate",
    items: [
      { path: "/investigations", label: "Investigations", icon: ScanSearch, priority: "P0", milestone: "M3" },
      { path: "/explorer", label: "Network Explorer", icon: Network, priority: "P0", milestone: "M3" },
      { path: "/accounts", label: "Account Intelligence", icon: UserSearch, priority: "P0", milestone: "M3" },
      { path: "/afce", label: "AFCE Reconstruction", icon: GitBranch, priority: "P0", milestone: "M4" },
      { path: "/chronos", label: "Chronos", icon: Clock, priority: "P0", milestone: "M5" },
      { path: "/prism", label: "Prism", icon: Split, priority: "P0", milestone: "M6" },
    ],
  },
  {
    group: "Intelligence",
    items: [
      { path: "/spectra", label: "Spectra Roles", icon: Sparkles, priority: "P0", milestone: "M5" },
      { path: "/aegis", label: "Aegis Bystanders", icon: Shield, priority: "P0", milestone: "M5" },
      { path: "/genome", label: "Genome", icon: Dna, priority: "P1", milestone: "M7" },
      { path: "/nexus", label: "Nexus", icon: Orbit, priority: "P1", milestone: "M7" },
    ],
  },
  {
    group: "Evidence",
    items: [
      { path: "/benchmarks", label: "Benchmarks", icon: BarChart3, priority: "P1", milestone: "M7" },
      { path: "/telemetry", label: "Telemetry", icon: Gauge, priority: "P1", milestone: "M7" },
      { path: "/reports", label: "Report", icon: FileText, priority: "P0", milestone: "M7" },
    ],
  },
];
