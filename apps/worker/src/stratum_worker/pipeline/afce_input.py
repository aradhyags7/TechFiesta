"""Strict AFCE input envelope preparation from real worker snapshot/config data.

Never invents transactions, graph metadata, or AFCE business configuration.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .adapters import LoadedSnapshot
from .errors import InvalidJobConfigError

_REQUIRED_MANIFEST_KEYS = ("dataset_id", "graph", "snapshot")
_REQUIRED_CONFIG_KEYS = (
    "candidate",
    "observed_at",
    "depth",
    "gap_seconds",
    "horizon_seconds",
    "max_paths",
    "overlap_bps",
)


def prepare_afce_envelope_payload(
    *,
    snapshot: LoadedSnapshot,
    job_configuration: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate and assemble ``{"batch", "manifest", "config"}`` for ``SubprocessAFCEAdapter``.

    Sources (in strict priority order, with zero fabricated defaults):
    - ``batch``: ``snapshot.payload["batch"]`` (list of ``domain/transaction`` v1 dicts).
    - ``manifest``: ``snapshot.payload["manifest"]`` (``dataset_id``, ``graph``, ``snapshot``).
    - ``config``: ``job_configuration["afce_config"]`` if supplied, else ``snapshot.payload["config"]``.
    """
    payload = snapshot.payload
    if not isinstance(payload, Mapping):
        raise InvalidJobConfigError(
            "LoadedSnapshot.payload must be a mapping supplying 'batch' and 'manifest'"
        )

    batch = payload.get("batch")
    if not isinstance(batch, list):
        raise InvalidJobConfigError("LoadedSnapshot.payload['batch'] must be a list of transactions")

    manifest = payload.get("manifest")
    if not isinstance(manifest, Mapping):
        raise InvalidJobConfigError("LoadedSnapshot.payload['manifest'] must be a mapping")
    missing_manifest = [k for k in _REQUIRED_MANIFEST_KEYS if k not in manifest]
    if missing_manifest:
        raise InvalidJobConfigError(
            f"AFCE manifest is missing required keys: {missing_manifest}"
        )

    if manifest["dataset_id"] != snapshot.dataset_id:
        raise InvalidJobConfigError(
            f"AFCE manifest.dataset_id '{manifest['dataset_id']}' does not match "
            f"snapshot.dataset_id '{snapshot.dataset_id}'"
        )
    snap_meta = manifest["snapshot"]
    if not isinstance(snap_meta, Mapping) or snap_meta.get("snapshot_id") != snapshot.snapshot_id:
        raise InvalidJobConfigError(
            "AFCE manifest.snapshot.snapshot_id does not match LoadedSnapshot.snapshot_id"
        )

    cfg_override = (job_configuration or {}).get("afce_config")
    config = cfg_override if cfg_override is not None else payload.get("config")
    if not isinstance(config, Mapping):
        raise InvalidJobConfigError(
            "AFCE config is missing: supply job configuration['afce_config'] or snapshot.payload['config']"
        )
    missing_cfg = [k for k in _REQUIRED_CONFIG_KEYS if k not in config]
    if missing_cfg:
        raise InvalidJobConfigError(
            f"AFCE config is missing required keys: {missing_cfg}"
        )

    return {
        "batch": batch,
        "manifest": dict(manifest),
        "config": dict(config),
    }
