"""Compare Faiss shortlists with the exact Nexus search on synthetic fingerprints."""

import json
import platform
from dataclasses import replace
from statistics import mean, median
from time import perf_counter_ns

import faiss
import numpy as np

from stratum_intelligence.genome.fingerprint import DESCRIPTOR_NAMES, DESCRIPTOR_VERSION
from stratum_intelligence.genome.normalization import FingerprintVector
from stratum_intelligence.genome.similarity import _candidate_key
from stratum_intelligence.nexus.similarity_leads import build_similarity_leads


SEED = 77
ARCHIVE_SIZE = 4096
QUERY_COUNT = 32
TOP_K = 10
MINIMUM_SHARED = 16
SETTINGS = ((10, 24), (40, 64), (160, 192))  # shortlist size and HNSW efSearch
HISTORY = "2026-01-01T00:00:00Z"
CUTOFF = "2026-01-02T00:00:00Z"
LATER = "2026-01-03T00:00:00Z"


def _fixture(missing_rate):
    """Build a fixed, single-profile archive that was available by the query cutoff."""
    rng = np.random.default_rng(SEED)
    centers = rng.normal(size=(16, len(DESCRIPTOR_NAMES)))
    size = ARCHIVE_SIZE + QUERY_COUNT
    values = centers[np.arange(size) % len(centers)] + rng.normal(scale=0.8, size=(size, len(DESCRIPTOR_NAMES)))
    present = rng.random(values.shape) >= missing_rate
    vectors = []
    for i, (row, known) in enumerate(zip(values, present, strict=True)):
        snapshot, as_of = ("archive", HISTORY) if i < ARCHIVE_SIZE else ("queries", CUTOFF)
        vectors.append(FingerprintVector(
            f"ring-{i:05d}", snapshot, as_of, "INR", "synthetic-run", DESCRIPTOR_VERSION,
            "synthetic-profile", DESCRIPTOR_NAMES,
            tuple(float(value) if measured else None for value, measured in zip(row, known, strict=True)),
        ))
    archive, queries = vectors[:ARCHIVE_SIZE], vectors[ARCHIVE_SIZE:]
    available_at = {_candidate_key(vector): vector.as_of for vector in vectors}
    return archive, queries, available_at


def _matrix(vectors):
    # Zero fill only in the shortlist representation. The exact reranker still sees None.
    matrix = np.array([
        [0.0 if value is None else value for value in vector.values] for vector in vectors
    ], dtype=np.float32)
    faiss.normalize_L2(matrix)
    return matrix


def _leads(query, candidates, available_at):
    return build_similarity_leads(
        query, candidates, available_at=available_at, minimum_shared=MINIMUM_SHARED, limit=TOP_K,
    )


def _verify_eligibility(query):
    """Ensure an unsafe shortlist still cannot emit excluded leads."""
    valid = replace(query, ring_id="eligible", snapshot_id="archive", as_of=HISTORY)
    future = replace(valid, ring_id="future", snapshot_id="later", as_of=LATER)
    late = replace(valid, ring_id="late")
    unknown = replace(valid, ring_id="unknown")
    same_ring = replace(valid, ring_id=query.ring_id)
    other_currency = replace(valid, ring_id="other-currency", currency="USD")
    other_profile = replace(valid, ring_id="other-profile", descriptor_version="other-profile")
    measured = next(value for value in query.values if value is not None and value != 0)
    sparse = replace(valid, ring_id="insufficient", values=tuple(
        measured if i == 0 else None for i in range(len(DESCRIPTOR_NAMES))
    ))
    availability = {
        _candidate_key(vector): vector.as_of for vector in (
            query, future, same_ring, other_currency, other_profile, sparse,
        )
    }
    availability[_candidate_key(valid)] = CUTOFF
    availability[_candidate_key(late)] = LATER
    expected = _leads(query, (valid,), availability)
    out = _leads(
        query, (valid, future, late, unknown, same_ring, other_currency, other_profile, sparse), availability,
    )
    assert len(expected) == 1 and out == expected and out[0].review_required


def _latency(times):
    return {
        "p50_ms": round(median(times) / 1_000_000, 3),
        "p95_ms": round(float(np.percentile(times, 95)) / 1_000_000, 3),
    }


def _shortlist(index, width, query, archive, available_at):
    _, labels = index.search(_matrix((query,)), width)
    return _leads(query, (archive[label] for label in labels[0] if label >= 0), available_at)


def _benchmark(missing_rate):
    archive, queries, available_at = _fixture(missing_rate)
    _verify_eligibility(queries[0])
    matrix = _matrix(archive)
    dimension = len(DESCRIPTOR_NAMES)
    flat = faiss.IndexFlatIP(dimension)
    hnsw = faiss.IndexHNSWFlat(dimension, 16, faiss.METRIC_INNER_PRODUCT)
    hnsw.hnsw.efConstruction = 100
    build_ms = {}
    for name, index in (("flat", flat), ("hnsw", hnsw)):
        start = perf_counter_ns()
        index.add(matrix)
        build_ms[name] = round((perf_counter_ns() - start) / 1_000_000, 3)

    _leads(queries[0], archive, available_at)  # warm up validation and the full scan
    exact, exact_times = [], []
    for query in queries:
        start = perf_counter_ns()
        hits = _leads(query, archive, available_at)
        exact_times.append(perf_counter_ns() - start)
        assert len(hits) == TOP_K
        exact.append(set(hits))

    results = []
    for width, ef_search in SETTINGS:
        hnsw.hnsw.efSearch = ef_search
        for name, index in (("flat", flat), ("hnsw", hnsw)):
            _shortlist(index, width, queries[0], archive, available_at)
            recall, times = [], []
            short_results = 0
            for query, expected in zip(queries, exact, strict=True):
                start = perf_counter_ns()
                hits = _shortlist(index, width, query, archive, available_at)
                times.append(perf_counter_ns() - start)
                recall.append(len(expected.intersection(hits)) / len(expected))
                short_results += len(hits) < TOP_K

            results.append({
                "index": name, "shortlist": width, "ef_search": ef_search if name == "hnsw" else None,
                "mean_recall_at_k": round(mean(recall), 5), "min_recall_at_k": round(min(recall), 5),
                "underfilled_queries": short_results, **_latency(times),
            })
    return {
        "missing_rate": missing_rate, "build_ms": build_ms, "exact": _latency(exact_times), "shortlists": results,
    }


if __name__ == "__main__":
    faiss.omp_set_num_threads(1)
    print(json.dumps({
        "platform": platform.platform(), "python": platform.python_version(), "faiss": faiss.__version__,
        "numpy": np.__version__, "seed": SEED, "archive_size": ARCHIVE_SIZE, "query_count": QUERY_COUNT,
        "dimensions": len(DESCRIPTOR_NAMES), "top_k": TOP_K, "minimum_shared": MINIMUM_SHARED,
        "scenarios": [_benchmark(rate) for rate in (0.0, 0.35)],
    }, indent=2))
