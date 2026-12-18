# Contributing

Use one issue and one short-lived branch per task, such as docs/flow-contract or feature/timeline. Start from current main. Check open work for overlapping files. List your intended paths in the issue. Use pull requests after bootstrap. Avoid direct pushes to main and never force-push shared branches.

Read [scope boundaries](docs/development/module-boundaries.md). If an upstream interface is missing, propose a contract change with a valid and invalid payload, migration notes and producer/consumer reviewers. Continue independent work against approved fixtures.

Before review, inspect the diff for unrelated files, verify examples and links, and list checks performed or unavailable. For future implementation include local tests, boundary cases and reproducible validation. No runnable checks are installed in this phase.

Ownership is currently a review convention. Activate CODEOWNERS only with verified GitHub handles and configure required review separately.
