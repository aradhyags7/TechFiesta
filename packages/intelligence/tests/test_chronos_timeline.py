import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from stratum_intelligence.chronos.lineage import CommunityRef
from stratum_intelligence.chronos.timeline import replay_fixture


FIXTURES = Path(__file__).with_name("fixtures")
INPUT = FIXTURES / "chronos-timeline-inputs.json"
EXPECTED = FIXTURES / "chronos-timeline-output.json"
SCHEMAS = FIXTURES.resolve().parents[3] / "contracts/schemas/v1/intelligence"
COMMAND = [sys.executable, "-B", "-m", "stratum_intelligence.chronos.timeline"]


@pytest.fixture
def payload():
    return json.loads(INPUT.read_bytes())


def test_validated_v1_output_matches_fixture_and_keeps_rich_evidence(payload):
    original = deepcopy(payload)
    result = replay_fixture(payload)
    timeline, emergence = result.timeline_record(), result.emergence_records()
    assert {"timeline": timeline, "emergence": emergence} == json.loads(EXPECTED.read_bytes())
    assert payload == original
    Draft202012Validator(json.loads((SCHEMAS / "timeline.schema.json").read_bytes())).validate(timeline)
    for record in emergence:
        Draft202012Validator(json.loads((SCHEMAS / "emergence.schema.json").read_bytes())).validate(record)

    assert result.identity == CommunityRef("snap-01", "ring-start")
    assert [point.metrics.transaction_count for point in result.evolution.snapshots] == [1, 1, 1, 1, 5, 5]
    assert result.lineage[4].continuations[0].current.ring_id == "ring-renamed"
    assert result.lineage[5].continuations[0].current.ring_id == "ring-later"
    assert result.change_points[0].confirmed_by.snapshot_id == "snap-06"
    assert result.emergence[0].evidence_ready_at == "2026-01-08T08:00:00Z"
    assert result.emergence[0].evidence_availability[0].observation.snapshot_id == "snap-01"


def test_lineage_enables_intelligence_comparisons_through_ring_rename(payload):
    result = replay_fixture(payload)
    change = result.evolution.changes[3]
    assert change.continuation is not None
    assert change.previous.candidate_score == 0.65
    assert change.current.candidate_score == 0.82
    assert change.candidate_score_change == pytest.approx(0.17)
    assert all(row.review_required for row in change.current.aegis.assessments)
    assert {
        row.run_id: row.attributed_incoming_minor for row in change.current.concentration
    } == {"run-alternative": 50, "run-shift": 80}
    comparison = change.compare_runs("run-baseline", "run-shift")
    assert comparison.accounts[-1].exposure_change_minor == 70
    assert comparison.accounts[-1].current.exposure.evidence_ids == ("ev-run-shift",)
    partial = change.compare_runs("run-baseline", "run-alternative")
    assert partial.accounts[-1].exposure_change_minor is None
    assert result.evolution.changes[-1].candidate_score_change is None


def test_unrelated_growth_does_not_trigger_a_ring_alert(payload):
    unrelated = {
        f"tx-{day}-{index}": {
            "source_account_id": f"outside-payer-{index}",
            "destination_account_id": "outside-recipient",
            "currency": "USD",
        }
        for day in (5, 6) for index in range(2, 6)
    }
    for transaction in payload["transactions"]:
        transaction.update(unrelated.get(transaction["transaction_id"], {}))
    for spectra in payload["spectra"]:
        for transaction in spectra["transactions"]:
            changes = unrelated.get(transaction["transaction_id"])
            if changes:
                transaction.update(changes)
                spectra["graph"]["account_ids"].append(changes["source_account_id"])
        if spectra["snapshot"]["snapshot_id"] == "snap-05":
            spectra["graph"]["account_ids"].append("outside-recipient")
    payload["detections"] = []

    result = replay_fixture(payload)
    points = result.evolution.snapshots
    assert [point.metrics.transaction_count for point in points] == [1] * 6
    assert all(point.metrics.directed_edge_count == 1 for point in points)
    assert all(point.metrics.value_by_currency_minor == {"INR": 100} for point in points)
    assert result.change_points == result.emergence == ()
    assert len(result.lineage[4].snapshot.observed_transfers) == 5
    assert points[4].aegis is not None

    payload["spectra"][1]["graph"]["transaction_ids"].remove("tx-5-2")
    with pytest.raises(ValueError, match="Spectra transactions differ"):
        replay_fixture(payload)


def test_scoped_activity_uses_each_snapshots_membership_and_keeps_boundary_transfers(payload):
    early = payload["transactions"][0]
    late = payload["transactions"][-1]
    payload["candidate_rings"][-1]["account_ids"].append("C")
    payload["transactions"] += [
        early | {"transaction_id": "early-incoming", "source_account_id": "C"},
        early | {"transaction_id": "early-outgoing", "destination_account_id": "D"},
        early | {"transaction_id": "unrelated-early", "source_account_id": "C", "destination_account_id": "D"},
        late | {"transaction_id": "related-late", "source_account_id": "C", "destination_account_id": "D"},
    ]
    result = replay_fixture(payload)
    first, *_, last = result.evolution.observed.snapshots
    assert result.identity == CommunityRef("snap-01", "ring-start")
    assert {transfer.transaction_id for transfer in first.observed_transfers} == {
        "tx-1-1", "early-incoming", "early-outgoing",
    }
    assert {transfer.transaction_id for transfer in last.observed_transfers} == {
        "tx-6-1", "tx-6-2", "tx-6-3", "tx-6-4", "tx-6-5", "related-late",
    }


def test_replay_is_deterministic_and_requires_the_confirmation_snapshot(payload):
    original = replay_fixture(payload)
    for key in ("snapshots", "transactions", "candidate_rings", "spectra"):
        payload[key].reverse()
    assert replay_fixture(payload) == original
    payload["snapshots"] = [row for row in payload["snapshots"] if row["snapshot_id"] != "snap-06"]
    payload["candidate_rings"] = [
        row for row in payload["candidate_rings"] if row["snapshot_id"] != "snap-06"
    ]
    del payload["available_at"]["snap-06"]
    payload["detections"] = []
    prefix = replay_fixture(payload)
    assert prefix.timeline_record()["snapshot_ids"] == original.timeline_record()["snapshot_ids"][:-1]
    assert prefix.lineage == original.lineage[:-1]
    assert prefix.change_points == prefix.emergence == ()


def test_terminal_split_is_visible_and_keeps_new_identities_off_the_selected_timeline(payload):
    later = payload["snapshots"][-1] | {
        "snapshot_id": "snap-07", "graph_id": "graph-07", "as_of": "2026-01-08T00:00:00Z",
    }
    payload["snapshots"].append(later)
    for ring_id, account in [("child-A", "A"), ("child-B", "B")]:
        payload["candidate_rings"].append(payload["candidate_rings"][-1] | {
            "ring_id": ring_id, "snapshot_id": "snap-07", "account_ids": [account],
        })
    result = replay_fixture(payload)
    assert result.timeline_record()["snapshot_ids"][-1] == "snap-06"
    split, = result.lineage[-1].events
    assert split.kind == "split"
    assert split.previous == (CommunityRef("snap-06", "ring-later"),)
    assert split.current == (CommunityRef("snap-07", "child-A"), CommunityRef("snap-07", "child-B"))


def test_missing_detection_log_preserves_only_the_supported_estimate(payload):
    payload["detections"] = []
    result = replay_fixture(payload)
    estimate, = result.emergence
    assert estimate.detected_at is None
    assert result.emergence_records() == []
    del payload["available_at"]["snap-01"]
    result = replay_fixture(payload)
    assert len(result.change_points) == 1
    assert result.emergence == ()


def test_rejects_a_mismatched_candidate_and_invalid_detection_links(payload):
    incompatible = deepcopy(payload)
    incompatible["spectra"][0]["candidate_ring"]["score"] = 0.51
    with pytest.raises(ValueError, match="differs from the lineage candidate"):
        replay_fixture(incompatible)
    incompatible = deepcopy(payload)
    incompatible["detections"][0]["confirmation_snapshot_id"] = "snap-05"
    with pytest.raises(ValueError, match="no matching confirmed change"):
        replay_fixture(incompatible)
    incompatible = deepcopy(payload)
    incompatible["detections"].append(incompatible["detections"][0])
    with pytest.raises(ValueError, match="duplicate recorded detection"):
        replay_fixture(incompatible)
    del payload["available_at"]["snap-01"]
    with pytest.raises(ValueError, match="missing evidence availability"):
        replay_fixture(payload)


def test_command_is_reproducible_and_rejects_backdated_output_without_printing(payload, tmp_path):
    first = subprocess.check_output([*COMMAND, str(INPUT)])
    assert first == subprocess.check_output([*COMMAND, str(INPUT)])
    assert json.loads(first) == json.loads(EXPECTED.read_bytes())
    payload["detections"][0]["detected_at"] = "2026-01-07T01:00:00Z"
    invalid = tmp_path / "invalid-timeline.json"
    invalid.write_text(json.dumps(payload), encoding="utf-8")
    failure = subprocess.run([*COMMAND, str(invalid)], capture_output=True)
    assert failure.returncode != 0
    assert failure.stdout == b""
    assert b"detection time precedes evidence availability" in failure.stderr


def test_invalid_detection_timestamp_cannot_be_hidden_as_a_missing_log(payload):
    payload["detections"][0]["detected_at"] = None
    with pytest.raises(ValidationError):
        replay_fixture(payload)


def test_shared_emergence_records_deduplicate_simultaneous_signals(payload):
    sources = {f"tx-{day}-{j}": f"new-payer-{j}" for day in (5, 6) for j in range(2, 6)}
    for transaction in payload["transactions"]:
        if transaction["transaction_id"] in sources:
            transaction["source_account_id"] = sources[transaction["transaction_id"]]
    for spectra in payload["spectra"]:
        for transaction in spectra["transactions"]:
            if transaction["transaction_id"] in sources:
                transaction["source_account_id"] = sources[transaction["transaction_id"]]
                spectra["graph"]["account_ids"].append(transaction["source_account_id"])
    payload["detections"] += [
        payload["detections"][0] | {"metric": metric}
        for metric in ("counterparty_pairs", "largest_fan_in")
    ]
    result = replay_fixture(payload)
    assert {item.change.metric for item in result.emergence} == {
        "counterparty_pairs", "largest_fan_in", "transaction_count",
    }
    assert result.emergence_records() == json.loads(EXPECTED.read_bytes())["emergence"]
