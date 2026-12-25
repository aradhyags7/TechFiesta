/**
 * The guided demo: the parts of the shell every view shares, then one step per
 * view in the navigation's order (Account Intelligence, still a placeholder, is
 * mentioned with the views). Each summary says only what the view does, from its
 * own header comment and labels, and is short enough to read in one step's time.
 *
 * A target is tried in order: the first thing found on the page is highlighted.
 * `panel` matches a panel by the start of its title (or a pattern); `sel` is a
 * CSS selector. With nothing found after a few seconds, the main view is highlighted. No target at
 * all means nothing is highlighted.
 */
export type TourTarget = { panel: string | RegExp } | { sel: string };

export interface TourStep {
  route: string;
  section: string;
  title: string;
  body: string;
  targets?: TourTarget[];
}

const MAIN: TourTarget = { sel: "main#main" };

export const TOUR_STEPS: TourStep[] = [
  {
    route: "/command-center",
    section: "Welcome",
    title: "A quick tour of STRATUM",
    body: "STRATUM helps investigate money-mule rings. Up here: the data source (synthetic fixture or live API), the case, snapshot and run in view, connection status, inspector and theme.",
    targets: [{ sel: "header" }],
  },
  {
    route: "/command-center",
    section: "Workstation",
    title: "Views",
    body: "Views are grouped by job: Operate, Investigate, Intelligence and Evidence. P1 marks later-priority views; Account Intelligence is still planned.",
    targets: [{ sel: 'nav[aria-label="Workstation views"]' }, { sel: 'button[aria-label="Open navigation"]' }],
  },
  {
    route: "/command-center",
    section: "Workstation",
    title: "Replay",
    body: "Play the recorded events back in order: pause, change the speed or jump to snapshots S1 to S3. Every view shows the case as known at this point.",
    targets: [{ sel: 'footer[aria-label="Playback controls"]' }],
  },
  {
    route: "/command-center",
    section: "Workstation",
    title: "Inspector",
    body: "Anything you select (a case, account, transfer, allocation, evidence item or role) opens here, and stays open as you switch views.",
    targets: [{ sel: 'aside[aria-label="Context inspector"]' }, { sel: 'button[aria-label="Toggle inspector"]' }],
  },
  {
    route: "/command-center",
    section: "Operate",
    title: "Command Center",
    body: "The starting point: the live transaction network, the stream of transfers as they arrive, and the queue of suspicious cases. Opening a case sets what every view works on.",
    targets: [MAIN],
  },
  {
    route: "/live",
    section: "Operate",
    title: "Live Intelligence",
    body: "Activity counted in this browser: transactions per minute by the time they happened, and the arrival rate over the last 60 seconds.",
    targets: [MAIN],
  },
  {
    route: "/lab",
    section: "Operate",
    title: "Stratum Lab",
    body: "Configure a simulation (checked against its contract), follow the job, replay its dataset, and compare detection output with the ground truth in evaluation mode.",
    targets: [MAIN],
  },
  {
    route: "/investigations",
    section: "Investigate",
    title: "Investigations",
    body: "Work a case: pick it, read its evidence and the transfers each item names, and record a reviewer decision. The decision changes no account.",
    targets: [MAIN],
  },
  {
    route: "/explorer",
    section: "Investigate",
    title: "Network Explorer",
    body: "The case's ring and its loaded neighbourhood at the replay point, with filters, highlights, layouts and an evidence drawer. Tools change the drawing, never the records.",
    targets: [MAIN],
  },
  {
    route: "/afce",
    section: "Investigate",
    title: "AFCE Reconstruction",
    body: "Where the money went. Bars are accounts, bands are transfers as wide as the observed amount, and the bright part is the attributed amount. Alternative allocations are never added up.",
    targets: [MAIN],
  },
  {
    route: "/chronos",
    section: "Investigate",
    title: "Chronos",
    body: "The network time machine: snapshots on a timeline with the ring's estimated emergence and detection, and the case graph at the snapshot reached.",
    targets: [MAIN],
  },
  {
    route: "/prism",
    section: "Investigate",
    title: "Prism",
    body: "Ask \"what if?\": leave accounts out of the case's AFCE run and set the supplied result beside the unchanged baseline. Nothing is calculated here.",
    targets: [MAIN],
  },
  {
    route: "/spectra",
    section: "Intelligence",
    title: "Spectra Roles",
    body: "The case graph coloured by each account's supplied role, with a legend that counts role records per snapshot. Select a role to find its accounts.",
    targets: [MAIN],
  },
  {
    route: "/aegis",
    section: "Intelligence",
    title: "Aegis Bystanders",
    body: "Who may be a bystander: an exposure layer on the graph (exposure is not involvement), the run's bystander assessments, and a reviewer decision.",
    targets: [MAIN],
  },
  {
    route: "/genome",
    section: "Intelligence",
    title: "Genome",
    body: "Each ring's supplied fund-flow fingerprint on aligned bars, with its descriptor values. Similarity links are listed as leads, never computed here.",
    targets: [MAIN],
  },
  {
    route: "/nexus",
    section: "Intelligence",
    title: "Nexus",
    body: "The network of rings, drawn only as supplied. Similarity links are leads; observed transfers and shared identifiers are solid. Pick a ring to open its case.",
    targets: [MAIN],
  },
  {
    route: "/benchmarks",
    section: "Evidence",
    title: "Benchmarks",
    body: "AFCE search metrics for the case's runs, exactly as supplied. Anything without a contract yet, like ML results, says Unavailable instead of showing a number.",
    targets: [MAIN],
  },
  {
    route: "/telemetry",
    section: "Evidence",
    title: "Telemetry",
    body: "Frame rate, long tasks, memory and the replay buffer, measured in this browser. Engine stream figures have no contract yet, so they say Unavailable.",
    targets: [MAIN],
  },
  {
    route: "/reports",
    section: "Evidence",
    title: "Report",
    body: "The case report, checked against its contract before it is shown. That's the tour: open a case, press Run live demo, and every view follows.",
    targets: [MAIN],
  },
];
