# Draft exchange format 1.0.0

JSON Schema 2020-12 in schemas/v1 defines wire structures. UTC timestamps end in Z. Amounts are integer minor units within the safe JSON integer range. Use opaque IDs scoped to the dataset. Do not combine currencies without a documented conversion. Treat score and confidence as normalized values, not calibrated probabilities unless validated.

Consumers select the declared schema version. Keep released schemas immutable. New optional fields require coordinated minor-version negotiation because objects are closed. Breaking changes require a new major directory and migration plan. Keep old examples for regression checks.

Check referenced IDs, time ordering, currency consistency, attribution capacity and snapshot membership separately. JSON Schema alone cannot enforce those invariants.
