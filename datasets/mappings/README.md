# Source-to-Canonical Mappings

Source-to-canonical field mappings live here. Every mapping targets `contracts/schemas/v1/domain/transaction.schema.json` (`1.0.0`) with `additionalProperties: false`.

## Rules

- Preserve original timestamps (UTC `Z`) and currencies (`^[A-Z]{3}$`).
- Represent money as positive integer `amount_minor` values; never coerce floats.
- Quarantine ambiguous mappings instead of silently coercing values.
- Retain missing counterparties as unknown. Do **not** invent sentinel IDs; coordinate any canonical sentinel value via `contracts/`.

## Current Mappings

- [synthetic-01.mapping.json](synthetic-01.mapping.json) — Identity mapping for `contracts/fixtures/minimal/transactions.json`.
