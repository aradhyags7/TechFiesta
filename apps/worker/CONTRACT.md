# Background jobs contract

## Receives
Job ID, dataset reference, snapshot and configuration.

## Provides
Versioned progress events and result references.

## Acceptance
Deduplicate retries by job ID. Publish success only after durable output. Call public engine and package interfaces.

Use contracts/ for shared field definitions. Include a representative example and an invalid or missing-data case with any proposed contract change.
