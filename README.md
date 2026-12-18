# TechFiesta

## Stratum · FT-04

Financial network investigation for suspected money-mule activity. The proposed workstation connects account scoring, time-ordered financial reconstruction, network roles, bystander review and evidence.

**Scaffold only.** This repository contains design contracts, contribution rules, synthetic examples and reserved directories. No application, trained model, benchmark result or runnable pipeline is included.

### Start here

1. Find your scope in [module boundaries](docs/development/module-boundaries.md). Claim one task and list the paths you will touch.
2. Read [contribution rules](CONTRIBUTING.md), the local AGENTS.md and CONTRACT.md.
3. Check [shared schemas](contracts/schemas/v1) and [example payloads](contracts/examples) before defining an interface.
4. Review the [architecture](ARCHITECTURE.md) and [data policy](SECURITY.md).

| Area | Location |
|---|---|
| Native Rust engine and Python bindings | [crates](crates) |
| Data preparation, ML, intelligence, simulation and reference solvers | [packages](packages) |
| API, background jobs and investigation workstation | [apps](apps) |
| Interfaces and fixtures | [contracts](contracts) |
| Validation | [tests](tests), [benchmarks](benchmarks), [experiments](experiments) |
| Design, research and pitch | [docs](docs), [research](research), [assets](assets) |

Empty directories use .gitkeep. Remove the marker when adding the first tracked file. Build manifests and lockfiles will be created during implementation.
