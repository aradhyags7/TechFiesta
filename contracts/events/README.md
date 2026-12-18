# Planned event channels

Use transactions.ingested, networks.candidate, analysis.completed and investigations.created. Each message carries event_id, schema_version, subject, occurred_at (UTC), run_id and payload. Deduplicate by event_id. Replay in source order per run. A seek starts a fresh stream generation. Do not apply stale events to a newer snapshot.
