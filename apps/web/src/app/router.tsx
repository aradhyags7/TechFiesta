import { createBrowserRouter, type RouteObject } from "react-router";
import { WorkstationLayout } from "@/layouts/WorkstationLayout";
import { CommandCenterView } from "@/features/command-center/View";
import { LiveIntelligenceView } from "@/features/live-intelligence/View";
import { NetworkExplorerView } from "@/features/network-explorer/View";
import { InvestigationsView } from "@/features/investigations/View";
import { AccountIntelligenceView } from "@/features/account-intelligence/View";
import { AfceView } from "@/features/afce/View";
import { ChronosView } from "@/features/chronos/View";
import { PrismView } from "@/features/prism/View";
import { SpectraView } from "@/features/spectra/View";
import { AegisView } from "@/features/aegis/View";
import { GenomeView } from "@/features/genome/View";
import { NexusView } from "@/features/nexus/View";
import { LaboratoryView } from "@/features/laboratory/View";
import { BenchmarksView } from "@/features/benchmarks/View";
import { TelemetryView } from "@/features/telemetry/View";
import { ReportMount } from "@/app/ReportMount";

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <WorkstationLayout />,
    children: [
      { index: true, element: <CommandCenterView /> },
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
