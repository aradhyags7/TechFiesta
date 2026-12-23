"""Build a dedicated SQLite demo database outside Git from the real AMLSim pipeline.

Usage:
    python scripts/build_amlsim_demo_db.py [--output PATH] [--snapshot-id ID] [--force]

Does NOT modify ``seed_synthetic_database()`` or any synthetic fixture.
Never fabricates scores, evidence, roles, or findings; zero-evidence runs are
recorded honestly with ``evidence_ids=[]``.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import json
import os
import pathlib
import re
import sqlite3
import sys
import tempfile
from collections.abc import Iterator
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
for _src in (
    REPO_ROOT / "apps" / "api" / "src",
    REPO_ROOT / "apps" / "worker" / "src",
    REPO_ROOT / "packages" / "data" / "src",
    REPO_ROOT / "packages" / "intelligence" / "src",
    REPO_ROOT / "packages" / "ml" / "src",
    REPO_ROOT / "packages" / "simulation" / "src",
):
    if str(_src) not in sys.path:
        sys.path.insert(0, str(_src))

from stratum_api.database import apply_migrations, connect  # noqa: E402


def default_output_path() -> pathlib.Path:
    local = os.environ.get("LOCALAPPDATA") or str(pathlib.Path.home())
    return pathlib.Path(local) / "STRATUM" / "demo" / "amlsim-demo.db"


_SNAPSHOT_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})$")


def derive_snapshot_as_of(snapshot_id: str) -> str:
    """Strictly parse a trailing YYYY-MM-DD from ``snapshot_id`` as UTC midnight."""
    match = _SNAPSHOT_DATE_RE.search(snapshot_id)
    if not match:
        raise ValueError(
            f"Snapshot ID '{snapshot_id}' does not end with a valid YYYY-MM-DD date; pass --as-of explicitly."
        )
    raw_date = match.group(1)
    # Validates calendar correctness (e.g., rejects 2017-02-30).
    datetime.date.fromisoformat(raw_date)
    return f"{raw_date}T00:00:00Z"


def materialize_live_case_records(
    conn: sqlite3.Connection,
    *,
    dataset_id: str,
    snapshot_id: str,
    run_id: str,
    currency: str,
    as_of: str,
    case_id: str,
    ring_ids: list[str],
    evidence_ids: list[str],
    risk_scores: list[dict[str, Any]],
    model_version: str,
    candidate: dict[str, Any] | None = None,
    status: str = "open",
) -> dict[str, Any]:
    """Insert minimal live-UI records derived strictly from real pipeline outputs.

    Preserves zero-evidence outcomes honestly: an empty ``evidence_ids`` list is
    stored as ``[]`` and never replaced with synthetic placeholders.
    """
    unique_rings = list(dict.fromkeys(r for r in ring_ids if r))
    unique_evidence = list(dict.fromkeys(e for e in evidence_ids if e))

    with conn:
        if candidate is not None:
            conn.execute(
                """INSERT INTO candidate_rings
                   (dataset_id, snapshot_id, run_id, currency, ring_id, account_ids_json, score)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (dataset_id, snapshot_id, run_id, currency, candidate["ring_id"],
                 json.dumps(candidate["account_ids"]), candidate["score"]),
            )
        conn.execute(
            """
            INSERT OR IGNORE INTO cases
                (case_id, dataset_id, status, current_run_id, ring_ids_json, evidence_ids_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                case_id,
                dataset_id,
                status,
                run_id,
                json.dumps(unique_rings, separators=(",", ":")),
                json.dumps(unique_evidence, separators=(",", ":")),
                as_of,
            ),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO case_runs (case_id, run_id, is_current, linked_at)
            VALUES (?, ?, 1, ?)
            """,
            (case_id, run_id, as_of),
        )

        inserted_scores = 0
        for row in risk_scores:
            account_id = row.get("account_id")
            score = row.get("score")
            if not isinstance(account_id, str) or not account_id:
                continue
            if not isinstance(score, (int, float)):
                continue
            score_id = str(row.get("score_id") or f"SCORE-{run_id}-{account_id}")
            conn.execute(
                """
                INSERT OR IGNORE INTO risk_scores
                    (score_id, dataset_id, snapshot_id, run_id, currency,
                     account_id, model_version, score, as_of)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    score_id,
                    dataset_id,
                    snapshot_id,
                    run_id,
                    currency,
                    account_id,
                    str(row.get("model_version") or model_version),
                    float(score),
                    str(row.get("as_of") or as_of),
                ),
            )
            inserted_scores += 1

        next_gen_row = conn.execute(
            "SELECT COALESCE(MAX(generation), 0) + 1 FROM event_generations"
        ).fetchone()
        generation = int(next_gen_row[0]) if next_gen_row else 1
        conn.execute(
            "INSERT OR IGNORE INTO event_generations (generation, run_id, created_at) VALUES (?, ?, ?)",
            (generation, run_id, as_of),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO event_log
                (event_id, schema_version, event_type, generation, subject,
                 occurred_at, run_id, payload_json)
            VALUES (?, '1.0.0', 'analysis.completed', ?, ?, ?, ?, ?)
            """,
            (
                f"EVT-{run_id}-completed",
                generation,
                run_id,
                as_of,
                run_id,
                json.dumps(
                    {
                        "case_id": case_id,
                        "dataset_id": dataset_id,
                        "snapshot_id": snapshot_id,
                        "evidence_count": len(unique_evidence),
                    },
                    separators=(",", ":"),
                ),
            ),
        )

    return {
        "case_id": case_id,
        "dataset_id": dataset_id,
        "snapshot_id": snapshot_id,
        "run_id": run_id,
        "ring_ids": unique_rings,
        "evidence_count": len(unique_evidence),
        "risk_score_count": inserted_scores,
        "event_generation": generation,
    }


_REQUIRED_CKPT_META = (
    "dataset_id",
    "currency",
    "feature_version",
    "training_label_cutoff",
)


@contextlib.contextmanager
def enriched_checkpoint_if_needed(
    checkpoint_path: pathlib.Path,
    *,
    metadata: dict[str, str],
) -> Iterator[pathlib.Path]:
    """Yield a temporary enriched copy if any required lineage key is missing.

    Never modifies the original checkpoint. Preserves all tensors, config, and
    standardizer entries unchanged. Automatically removes temporary files.
    """
    import torch

    ckpt = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    missing = [k for k in _REQUIRED_CKPT_META if k not in ckpt]
    if not missing:
        yield checkpoint_path
        return

    enriched = dict(ckpt)
    for key in missing:
        if key not in metadata or not metadata[key]:
            raise ValueError(f"Missing verified metadata value for checkpoint key '{key}'.")
        enriched[key] = metadata[key]

    with tempfile.TemporaryDirectory(prefix="stratum-ckpt-") as tmp_dir:
        tmp_path = pathlib.Path(tmp_dir) / checkpoint_path.name
        torch.save(enriched, tmp_path)
        yield tmp_path


def _check_artifacts(
    *,
    benchmark_dir: pathlib.Path,
    inputs_dir: pathlib.Path,
    checkpoint: pathlib.Path,
    cli_binary: pathlib.Path,
) -> list[str]:
    missing: list[str] = []
    for label, path in (
        ("benchmark_dir", benchmark_dir),
        ("inputs_dir", inputs_dir),
        ("checkpoint", checkpoint),
        ("cli_binary", cli_binary),
    ):
        if not path.exists():
            missing.append(f"{label}: {path}")
    return missing


def build_demo_db(args: argparse.Namespace) -> dict[str, Any]:
    output_path = pathlib.Path(args.output)
    if output_path.exists():
        if not args.force:
            raise FileExistsError(
                f"Refusing to overwrite existing database at {output_path}. Pass --force to replace it."
            )
        output_path.unlink()

    base = pathlib.Path(os.environ.get("LOCALAPPDATA") or str(pathlib.Path.home())) / "STRATUM"
    benchmark_dir = pathlib.Path(args.benchmark_dir or (base / "benchmarks" / "amlsim-24k-v1"))
    inputs_dir = pathlib.Path(args.inputs_dir or (base / "benchmarks" / "amlsim-24k-inputs-v1"))
    checkpoint = pathlib.Path(
        args.checkpoint or (base / "models" / "experiments" / "exp2" / "exp2-pw161_8-ep80-fg0.pt")
    )
    cli_binary = pathlib.Path(
        args.cli_binary or (REPO_ROOT / "crates" / "target" / "release" / "stratum-cli.exe")
    )

    missing = _check_artifacts(
        benchmark_dir=benchmark_dir,
        inputs_dir=inputs_dir,
        checkpoint=checkpoint,
        cli_binary=cli_binary,
    )
    if missing:
        raise FileNotFoundError("Missing required artifacts:\n  - " + "\n  - ".join(missing))

    from stratum_worker.pipeline.adapters import SubprocessAFCEAdapter
    from stratum_worker.pipeline.afce_input import prepare_afce_envelope_payload
    from stratum_worker.pipeline.amlsim_loader import AMLSimDatasetLoader
    from stratum_worker.pipeline.intelligence_adapter import (
        StratumIntelligenceAdapter,
        build_spectra_payload,
    )
    from stratum_worker.pipeline.ml_adapter import (
        GraphSAGEMLAdapter,
        candidate_to_afce_inputs,
    )
    from stratum_worker.pipeline.persistence_adapter import SQLiteLineagePersistenceAdapter

    loader = AMLSimDatasetLoader(
        benchmarks_root=benchmark_dir.parent,
        inputs_version=inputs_dir.name,
    )
    snapshot_as_of = args.as_of or derive_snapshot_as_of(args.snapshot_id)
    snapshot = loader.load(
        dataset_id=args.dataset_id,
        dataset_version=args.dataset_version,
        snapshot_id=args.snapshot_id,
        as_of=snapshot_as_of,
    )

    run_id = args.run_id or f"run-{args.snapshot_id}"
    ckpt_metadata = {
        "dataset_id": snapshot.dataset_id,
        "currency": snapshot.currency,
        "feature_version": "account-features-v1",
        "training_label_cutoff": "2017-02-06T00:00:00Z",
    }
    with enriched_checkpoint_if_needed(checkpoint, metadata=ckpt_metadata) as loadable_ckpt:
        ml_adapter = GraphSAGEMLAdapter.from_checkpoint(loadable_ckpt)
    # AMLSim timestamps have daily resolution. Use a two-day tracing window so
    # a next-day continuation has positive temporal reward.
    override = {"gap_seconds": 172800, "horizon_seconds": 172800, "depth": 2}
    if args.afce_config:
        supplied = json.loads(pathlib.Path(args.afce_config).read_text(encoding="utf-8"))
        if not isinstance(supplied, dict):
            raise ValueError("--afce-config must contain a JSON object.")
        override.update(supplied)
    ml_output = ml_adapter.infer(snapshot, run_id=run_id,
                                 max_forward_gap_seconds=min(override["gap_seconds"], override["horizon_seconds"]))

    selection = ml_output
    if args.seed_transaction_id:
        from dataclasses import replace

        seed = next((tx for tx in snapshot.payload["batch"]
                     if tx["transaction_id"] == args.seed_transaction_id), None)
        if seed is None:
            raise ValueError("Requested seed is outside the visible snapshot")
        candidate = next((item for item in ml_output.candidates
                          if seed["destination_account_id"] in item.ring.account_ids), None)
        if candidate is None:
            raise ValueError("Requested seed does not enter a Leiden candidate")
        hints = replace(candidate.hints, seed_transaction_ids=(args.seed_transaction_id,))
        selection = replace(ml_output, candidates=(replace(candidate, hints=hints),))

    afce_request, afce_config = candidate_to_afce_inputs(
        selection,
        run_id=run_id,
        observed_at=snapshot.as_of,
    )
    afce_config.update(override)
    envelope = prepare_afce_envelope_payload(
        snapshot=snapshot,
        job_configuration={"afce_config": afce_config},
    )
    afce_snapshot = type(snapshot)(
        dataset_id=snapshot.dataset_id,
        dataset_version=snapshot.dataset_version,
        snapshot_id=snapshot.snapshot_id,
        as_of=snapshot.as_of,
        currency=snapshot.currency,
        payload=envelope,
    )
    afce_adapter = SubprocessAFCEAdapter(cli_path=cli_binary)
    afce_output = afce_adapter.run(afce_request, snapshot=afce_snapshot)

    spectra_payload = build_spectra_payload(
        snapshot=afce_snapshot,
        afce_request=afce_request,
        afce_config=afce_config,
        afce_output=afce_output,
    )
    spectra_snapshot = type(snapshot)(
        dataset_id=snapshot.dataset_id,
        dataset_version=snapshot.dataset_version,
        snapshot_id=snapshot.snapshot_id,
        as_of=snapshot.as_of,
        currency=snapshot.currency,
        payload=spectra_payload,
    )
    intelligence_adapter = StratumIntelligenceAdapter()
    intelligence_output = intelligence_adapter.process(
        afce_output,
        snapshot=spectra_snapshot,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(str(output_path))
    try:
        apply_migrations(conn)
        persistence = SQLiteLineagePersistenceAdapter(conn)
        persistence.persist_run(
            snapshot=snapshot,
            run_id=run_id,
            ml_output=ml_output,
            afce_output=afce_output,
            intelligence_output=intelligence_output,
        )

        candidate = afce_config["candidate"]
        ring_ids = [afce_request["ring_id"]]
        evidence_ids = list(afce_output.result.get("evidence_ids", []))
        risk_scores = list(ml_output.risk_scores)
        model_version = str(getattr(ml_output, "model_version", None) or checkpoint.stem)

        summary = materialize_live_case_records(
            conn,
            dataset_id=snapshot.dataset_id,
            snapshot_id=snapshot.snapshot_id,
            run_id=run_id,
            currency=snapshot.currency,
            as_of=snapshot.as_of,
            case_id=args.case_id or f"CASE-{args.snapshot_id}",
            ring_ids=ring_ids,
            candidate=candidate,
            evidence_ids=evidence_ids,
            risk_scores=risk_scores,
            model_version=model_version,
        )
        summary["database_path"] = str(output_path)
        summary["run_status"] = "completed"
        summary["unavailable_outputs"] = [
            "transactions",
            "flow_allocations",
            "explanations",
            "emergence",
            "fingerprints",
        ]
        return summary
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a dedicated real AMLSim demo SQLite DB.")
    parser.add_argument("--output", default=str(default_output_path()))
    parser.add_argument("--dataset-id", default="amlsim-24k")
    parser.add_argument("--dataset-version", default="amlsim-24k-v1")
    parser.add_argument("--snapshot-id", default="amlsim-24k-2017-02-11")
    parser.add_argument("--as-of", default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--case-id", default=None)
    parser.add_argument("--benchmark-dir", default=None)
    parser.add_argument("--inputs-dir", default=None)
    parser.add_argument("--checkpoint", default=None)
    parser.add_argument("--cli-binary", default=None)
    parser.add_argument("--afce-config", default=None)
    parser.add_argument("--seed-transaction-id", help="Investigate a visible receipt into a Leiden candidate")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    summary = build_demo_db(args)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
