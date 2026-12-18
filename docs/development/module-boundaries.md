# Module boundaries

One contributor per active task. Record the branch, owned paths, public inputs and expected outputs in the issue before editing. The most specific path wins.

| Scope | Writable paths |
|---|---|
| Native algorithms | crates/, packages/reference/, benchmarks/, research/mathematics/, experiments/ablations/afce/ |
| Graph learning | packages/ml/, experiments/ablations/graph_learning/, experiments/ablations/pu_learning/ |
| Data and services | packages/data/, apps/api/, apps/worker/, infrastructure/, datasets/specifications/, datasets/mappings/ |
| Workstation | apps/web/ except the reports subtree |
| Network intelligence | packages/intelligence/, packages/simulation/, experiments/ablations/fingerprinting/, experiments/ablations/bystander/ |
| Reporting and validation | apps/web/src/features/reports/, docs/presentation/, docs/validation/, assets/presentation/, assets/demo/ |

All remaining paths are shared. Coordinate shared work in a separate PR reviewed by affected owners. This includes contracts, root configuration, CI, common tests and lockfiles. A consuming team may read other modules and use their published interfaces. It must request upstream changes instead of editing another scope.

Report components consume the report payload. The workstation owner mounts the report view. The simulation package defines scenarios, the native simulator executes accelerated runs, and the worker schedules them. The ML package proposes candidate rings. Intelligence refines their priority without overwriting the original score.
