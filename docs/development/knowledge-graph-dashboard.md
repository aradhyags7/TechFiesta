# Codebase Knowledge Graph Dashboard

This repository includes a pre-generated **Understand Anything** knowledge graph in `.ua/` covering all **892 files**, **9 architectural layers**, a **10-step guided tour**, and per-file **code lessons**.

You can explore it locally in your browser — **no AI plugin, no LLM, and no API keys required**. Everything runs read-only from disk.

---

## Prerequisites

- **Node.js ≥ 18** (includes `npx`)
  - Check with:
    ```bash
    node -v
    ```

---

## Quick Start

1. **Pull the branch** containing the knowledge graph (skip if already merged into `main`):

   ```bash
   git fetch origin
   git checkout docs/understand-knowledge-graph
   ```

2. **Start the local dashboard server** from the repository root:

   ```bash
   npx https://github.com/KnowifyLab/Understand-Anything/releases/latest/download/understand-anything-viewer.tgz .
   ```

3. **Open the tokenized URL** printed in your terminal:

   ```text
   🔑  Dashboard URL: http://127.0.0.1:5173/?token=<TOKEN>
   ```

   The viewer usually opens your default browser automatically. If it doesn't, copy and paste the **entire URL including `?token=...`** into your browser.

4. **Stop the server** when you're done by pressing `Ctrl+C` in the terminal.

---

## What You Can Explore

- **Interactive Graph:** Pan, zoom, and click any file, class, or function node to see summaries, imports, and call relationships.
- **Architectural Layers:** Filter by the 9 system layers (Web Investigation Workstation, API & Background Worker, Data & ML Pipeline, Intelligence & Simulation, Contracts & Schemas, Native Rust Engine, Benchmarks & Testing, Infrastructure & Tooling, Documentation & Governance).
- **Guided Tour:** Follow the 10-step walkthrough starting from `README.md` through contracts, Rust engine, data/ML packages, API/worker, and the web workstation.
- **Code Lessons:** Click tour-covered files to read line-by-line explanations.
- **Search:** Fuzzy-search files, symbols, and descriptions across the repository.

---

## Troubleshooting

- **"Access Token Required" screen:** Make sure you opened the full URL printed in the terminal **including `?token=...`**, not just `http://127.0.0.1:5173/`.
- **Port 5173 already in use:** The viewer automatically picks the next available port — use the exact URL printed in the terminal.
- **Missing `.ua/knowledge-graph.json`:** Confirm you are running the command from the repository root and that you are on the branch containing `.ua/`.

---

## Updating the Graph (Optional)

You only need to regenerate the graph after major codebase changes. If you have the [Understand Anything](https://github.com/KnowifyLab/Understand-Anything) plugin installed in your AI coding tool (Antigravity, Claude Code, Cursor, Codex, etc.), run `/understand` from the repo root. Subsequent runs are incremental and only re-analyze changed files.

> **Note:** Local cache and scratch directories (`.ua/cache/`, `.ua/intermediate/`, `.ua/.trash-*/`, `.ua/tmp/`) are already gitignored. Only the 6 files at the root of `.ua/` should be committed.
