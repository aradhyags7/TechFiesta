# Planned event channels and SSE transport

Channels: `transactions.ingested`, `networks.candidate`, `analysis.completed`, and `investigations.created`.

Each application event conforms to [`schemas/v1/events/envelope.schema.json`](../schemas/v1/events/envelope.schema.json) and carries:
- `schema_version` (`1.0.0`)
- `event_id` (non-empty string, deduplication key)
- `event_type` (one of the four channels above)
- `generation` (integer >= 1; incremented whenever a fresh replay/seek stream begins)
- `subject` (non-empty string)
- `occurred_at` (UTC RFC 3339 timestamp ending in `Z`)
- `run_id` (non-empty string)
- `payload` (JSON object; per-channel payload schemas are not yet defined and remain open until finalized)

## Transport: Server-Sent Events (SSE)

- **Replay:** Clients resume streams using the standard `Last-Event-ID` header. Replay emits events in source order per run.
- **Generations:** Seeking to a new snapshot or starting a fresh replay increments `generation`. Clients must discard obsolete events from older generations and must not apply stale events to a newer snapshot.
- **Deduplication:** Consumers deduplicate application events by `event_id`.
- **Heartbeats:** Keepalive heartbeat comments (e.g., `: keepalive`) are SSE transport frames, **not** application events, and do not conform to `events/envelope`.
