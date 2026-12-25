"""Export validated Nexus v1 records and replay a synthetic snapshot."""

import argparse
import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from itertools import chain
from pathlib import Path

from jsonschema import ValidationError

from ..genome.normalization import FingerprintVector, _utc_key
from ..genome.similarity import _candidate_key, _validated_layout
from ..spectra.inputs import Record
from ..spectra.pipeline import _validator
from .connections import NexusConnections, analyze_nexus_connections
from .network_links import ObservedNetwork, build_observed_links
from .operation_graph import NexusGraph, build_operation_graph
from .operations import OperationCandidate, find_candidate_operations
from .shared_entities import IdentifierAssociation, SharedNetworkLink, build_shared_links
from .similarity_leads import SimilarityLead, build_similarity_leads


@dataclass(frozen=True)
class NexusHandoff:
    graph: NexusGraph
    operations: tuple[OperationCandidate, ...]
    connections: NexusConnections

    def network_link_records(self) -> list[dict[str, object]]:
        """Export one v1 record per directed or canonical ring pair and kind."""
        similarities = (edge for edge in self.graph.edges if edge.kind == "similarity")
        projected = {}
        for edge in chain(self.graph.supporting_edges(), similarities):
            link = edge.evidence
            if isinstance(link, SharedNetworkLink):
                if not link.identifiers:
                    continue
                kind = "shared_identifier"
                evidence_ids = {
                    item.evidence_id
                    for identifier in link.identifiers
                    for item in (*identifier.source_associations, *identifier.target_associations)
                }
            else:
                kind, evidence_ids = edge.kind, set()
            key = edge.source.ring_id, edge.target.ring_id, kind
            projected.setdefault(key, set()).update(evidence_ids)

        records = []
        validate = _validator("intelligence/network-link").validate
        for (source_id, target_id, kind), evidence_ids in sorted(projected.items()):
            record = {
                "schema_version": "1.0.0", "source_ring_id": source_id,
                "target_ring_id": target_id, "kind": kind, "evidence_ids": sorted(evidence_ids),
            }
            validate(record)
            records.append(record)
        return records

    def operation_records(self) -> list[dict[str, object]]:
        """Export candidate memberships and their existing evidence references."""
        records = []
        validate = _validator("intelligence/operation").validate
        for operation in self.operations:
            record = {
                "schema_version": "1.0.0", "operation_id": operation.operation_id,
                "ring_ids": list(operation.ring_ids), "evidence_ids": list(operation.evidence_ids),
            }
            validate(record)
            records.append(record)
        return records


def build_nexus_handoff(graph: NexusGraph) -> NexusHandoff:
    """Prepare the v1 exports alongside the full evidence available for review."""
    return NexusHandoff(graph, find_candidate_operations(graph), analyze_nexus_connections(graph))


def _assemble_snapshot_handoff(
    observed: ObservedNetwork, *, requests: Iterable[Record], evidence: Iterable[Record],
    identifier_associations: Iterable[IdentifierAssociation], similarity_leads: Iterable[SimilarityLead],
    review_at: str | None,
) -> NexusHandoff:
    shared = build_shared_links(
        observed, requests=requests, evidence=evidence, identifier_associations=identifier_associations,
    )
    return build_nexus_handoff(build_operation_graph(
        observed, shared_links=shared, similarity_leads=similarity_leads, review_at=review_at,
    ))


def run_nexus_handoff(
    *, snapshot: Record, graph: Record, candidate_rings: Iterable[Record], transactions: Iterable[Record],
    requests: Iterable[Record] = (), evidence: Iterable[Record] = (),
    identifier_associations: Iterable[IdentifierAssociation] = (), similarity_leads: Iterable[SimilarityLead] = (),
    review_at: str | None = None,
) -> NexusHandoff:
    """Build the Nexus handoff from one frozen snapshot and its upstream records."""
    observed = build_observed_links(
        snapshot=snapshot, graph=graph, candidate_rings=candidate_rings, transactions=transactions,
    )
    return _assemble_snapshot_handoff(
        observed, requests=requests, evidence=evidence, identifier_associations=identifier_associations,
        similarity_leads=similarity_leads, review_at=review_at,
    )


def _fixture_leads(network: ObservedNetwork, rows: list[Record]) -> tuple[SimilarityLead, ...]:
    current_rings = {ring.ring_id for ring in network.rings}
    cutoff = _utc_key(network.as_of)
    candidates = []
    queries = []
    available_at = {}
    for row in rows:
        if not isinstance(row, Mapping) or row.keys() != {"vector", "available_at"}:
            raise ValueError("expected a Nexus fingerprint vector and its availability")
        vector = row["vector"]
        if not isinstance(vector, Mapping) or any(
            not isinstance(vector.get(key), list) for key in ("descriptor_names", "values")
        ):
            raise ValueError("Nexus fingerprint descriptor names and values must be arrays")
        fingerprint = FingerprintVector(**(dict(vector) | {
            "descriptor_names": tuple(vector["descriptor_names"]), "values": tuple(vector["values"]),
        }))
        _validated_layout(fingerprint)
        key = _candidate_key(fingerprint)
        if key in available_at:
            raise ValueError(f"duplicate Nexus fingerprint: {key}")
        snapshot_cutoff = _utc_key(fingerprint.as_of)
        if _utc_key(row["available_at"]) < snapshot_cutoff:
            raise ValueError("Nexus fingerprint availability precedes its snapshot")
        available_at[key] = row["available_at"]
        if fingerprint.snapshot_id == network.snapshot_id:
            if fingerprint.ring_id not in current_rings or snapshot_cutoff != cutoff:
                raise ValueError("Nexus query fingerprint does not match a current ring and snapshot")
            queries.append(fingerprint)
        else:
            candidates.append(fingerprint)
    return tuple(
        lead for query in queries for lead in build_similarity_leads(query, candidates, available_at=available_at)
    )


def replay_fixture(payload: Record) -> NexusHandoff:
    """Replay the synthetic ledger, shared evidence and normalized fingerprints."""
    required = {"snapshot", "graph", "candidate_rings", "transactions"}
    optional = {"requests", "evidence", "identifier_associations", "fingerprints", "review_at"}
    if not isinstance(payload, Mapping) or required - payload.keys() or payload.keys() - required - optional:
        raise ValueError("expected a Nexus fixture with a snapshot, graph, rings and transactions")
    for key in sorted((required | optional) - {"snapshot", "graph", "review_at"}):
        if not isinstance(payload.get(key, []), list):
            raise ValueError(f"Nexus fixture {key} must be an array")

    observed = build_observed_links(**{key: payload[key] for key in required})
    return _assemble_snapshot_handoff(
        observed, requests=payload.get("requests", ()), evidence=payload.get("evidence", ()),
        identifier_associations=(IdentifierAssociation(**row) for row in payload.get("identifier_associations", ())),
        similarity_leads=_fixture_leads(observed, payload.get("fingerprints", [])),
        review_at=payload.get("review_at"),
    )


def _replay_output(handoff: NexusHandoff) -> dict[str, object]:
    graph = handoff.graph
    return {
        "network_links": handoff.network_link_records(),
        "operations": handoff.operation_records(),
        "review": {
            "nodes": [asdict(node) for node in graph.nodes],
            "edges": [dict(asdict(edge), kind=edge.kind, directed=edge.directed) for edge in graph.edges],
            "ambiguous_transfers": [asdict(item) for item in graph.observed.ambiguous_transfers],
            "connections": asdict(handoff.connections),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="path to a synthetic Nexus fixture")
    args = parser.parse_args()
    try:
        handoff = replay_fixture(json.loads(args.fixture.read_bytes()))
        print(json.dumps(_replay_output(handoff), indent=2, allow_nan=False))
    except (ValueError, TypeError, OverflowError, OSError, ValidationError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
