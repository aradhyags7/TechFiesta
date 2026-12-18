# Native engine

Follow root AGENTS.md and docs/development/module-boundaries.md. Work only within crates/ for this task. Nested scopes take precedence. Keep graph, allocation, AFCE and Prism separate. Preserve event IDs and integer capacity. Never mutate the source graph during a counterfactual.

For changes in another scope, document the required interface and request review separately.
