"""Worker-facing API for normalized, small JSON payloads."""
import json

from ._native import NativeError, Snapshot, close_snapshot
from . import _native

__all__ = ["NativeError", "Snapshot", "load_snapshot", "run_afce", "run_prism",
           "generate_simulation", "close_snapshot"]


def generate_simulation(schedule) -> dict:
    """Execute a seeded, synthetic transfer schedule without evaluation labels."""
    return json.loads(_native.generate_simulation(_encode(schedule)))


def _encode(value):
    try:
        return json.dumps(value, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError, RecursionError) as exc:
        raise NativeError("invalid_json") from exc


def load_snapshot(batch, manifest) -> Snapshot:
    """Copy normalized records into an immutable, reusable native snapshot."""
    return _native.load_snapshot(_encode(batch), _encode(manifest))


def run_afce(handle: Snapshot, request, config) -> dict:
    """Run AFCE with explicit seeds. Only the records inside v1 are wire objects."""
    return json.loads(_native.run_afce(handle, _encode(request), _encode(config)))


def run_prism(handle: Snapshot, baseline, request) -> dict:
    """Compare a verified AFCE response to one account-exclusion scenario."""
    return json.loads(_native.run_prism(handle, _encode(baseline), _encode(request)))
