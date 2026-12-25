import { lazy, Suspense, type ComponentType } from "react";
import { createBrowserRouter, Navigate, useLocation, type RouteObject } from "react-router";
import { WorkstationLayout } from "@/layouts/WorkstationLayout";
import { ReportMount } from "@/app/ReportMount";

/** Each view is its own chunk, so the graph and chart libraries load only where they are used. */
const view = <K extends string>(load: () => Promise<Record<K, ComponentType>>, name: K) =>
  lazy(async () => ({ default: (await load())[name] }));

const CommandCenterView = view(() => import("@/features/command-center/View"), "CommandCenterView");
const LiveIntelligenceView = view(() => import("@/features/live-intelligence/View"), "LiveIntelligenceView");
const NetworkExplorerView = view(() => import("@/features/network-explorer/View"), "NetworkExplorerView");
const InvestigationsView = view(() => import("@/features/investigations/View"), "InvestigationsView");
const AccountIntelligenceView = view(() => import("@/features/account-intelligence/View"), "AccountIntelligenceView");
const AfceView = view(() => import("@/features/afce/View"), "AfceView");
const ChronosView = view(() => import("@/features/chronos/View"), "ChronosView");
const PrismView = view(() => import("@/features/prism/View"), "PrismView");
const SpectraView = view(() => import("@/features/spectra/View"), "SpectraView");
const AegisView = view(() => import("@/features/aegis/View"), "AegisView");
const GenomeView = view(() => import("@/features/genome/View"), "GenomeView");
const NexusView = view(() => import("@/features/nexus/View"), "NexusView");
const LaboratoryView = view(() => import("@/features/laboratory/View"), "LaboratoryView");
const BenchmarksView = view(() => import("@/features/benchmarks/View"), "BenchmarksView");
const TelemetryView = view(() => import("@/features/telemetry/View"), "TelemetryView");
const VisualsView = view(() => import("@/features/visuals/View"), "VisualsView");
const HomepageView = view(() => import("@/features/homepage/View"), "HomepageView");

/**
 * The bare address is the homepage. A link from before the Command Center had its own
 * path (/?case_id=...) still opens the Command Center, with its case.
 */
function Root() {
  const { search, hash } = useLocation();
  if (search) return <Navigate replace to={{ pathname: "/command-center", search, hash }} />;
  return <Suspense fallback={null}><HomepageView /></Suspense>;
}

export const routes: RouteObject[] = [
  // Outside the workstation shell: the graphs lesson while it is reviewed.
  { path: "/artifacts/visuals", element: <Suspense fallback={null}><VisualsView /></Suspense> },
  // The homepage, outside the workstation shell, at the bare address. /welcome was its old path.
  { path: "/", element: <Root /> },
  { path: "/welcome", element: <Navigate replace to="/" /> },
  {
    element: <WorkstationLayout />,
    children: [
      { path: "command-center", element: <CommandCenterView /> },
      { path: "live", element: <LiveIntelligenceView /> },
      { path: "investigations", element: <InvestigationsView /> },
      { path: "explorer", element: <NetworkExplorerView /> },
      { path: "accounts", element: <AccountIntelligenceView /> },
      { path: "afce", element: <AfceView /> },
      { path: "chronos", element: <ChronosView /> },
      { path: "prism", element: <PrismView /> },
      { path: "spectra", element: <SpectraView /> },
      { path: "aegis", element: <AegisView /> },
      { path: "genome", element: <GenomeView /> },
      { path: "nexus", element: <NexusView /> },
      { path: "lab", element: <LaboratoryView /> },
      { path: "benchmarks", element: <BenchmarksView /> },
      { path: "telemetry", element: <TelemetryView /> },
      { path: "reports", element: <ReportMount /> },
    ],
  },
];

export const router = createBrowserRouter(routes);
