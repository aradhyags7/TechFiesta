# Background jobs

Follow root AGENTS.md and docs/development/module-boundaries.md. Work only within apps/worker/ for this task. Nested scopes take precedence. Deduplicate retries by job ID. Publish success only after durable output. Call public engine and package interfaces.

For changes in another scope, document the required interface and request review separately.
