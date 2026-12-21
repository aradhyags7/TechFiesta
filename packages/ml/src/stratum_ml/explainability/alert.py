"""Render one evidence-linked L7 explanation from validated run records."""

from collections import Counter


def render_alert(case_id, candidate, response, *, evidence_id=None, roles=(), assessments=()):
    """Render a closed v1 explanation from a candidate and native AFCE response.

    ``evidence_id`` selects a single published witness when a run has several.
    Optional Spectra and Aegis records must come from the selected review.
    """
    if not case_id.strip():
        raise ValueError("A case ID is required")
    manifest = response["manifest"]
    context = manifest["context"]
    if (candidate["ring_id"], candidate["snapshot_id"], candidate["score"]) != (
        context["ring_id"], context["snapshot_id"], context["candidate_score"]
    ) or set(candidate["account_ids"]) != set(context["candidate_accounts"]):
        raise ValueError("AFCE context does not match the candidate")

    members = set(candidate["account_ids"])
    lines = [
        f"Candidate ring contains {len(members)} accounts in snapshot {candidate['snapshot_id']}.",
        f"Original candidate score {candidate['score']:.6f}.",
    ]
    v1 = response["v1"]
    evidence_ids = []
    if not manifest["certified"] or v1 is None:
        lines.append("Certified AFCE evidence is unavailable for this alert.")
    else:
        result = v1["result"]
        if (result["run_id"], result["snapshot_id"]) != (context["run_id"], context["snapshot_id"]):
            raise ValueError("AFCE result belongs to a different run or snapshot")
        if result["budget_exhausted"]:
            raise ValueError("A certified AFCE result cannot be budget-exhausted")
        evidence = {item["evidence_id"]: item for item in v1["evidence"]}
        if sorted(evidence) != sorted(result["evidence_ids"]) or len(evidence) != len(v1["evidence"]):
            raise ValueError("AFCE evidence references do not resolve")
        if evidence_id is None and len(evidence) == 1:
            evidence_id = next(iter(evidence))
        if evidence_id is None and evidence:
            raise ValueError("Select one evidence ID for an alert with multiple witnesses")
        if evidence_id is None:
            lines.append("AFCE found no certified path in this run.")
        else:
            lead, amount, currency = _resolve_witness(response, evidence, evidence_id)
            evidence_ids.append(evidence_id)
            lines.append(f"AFCE attributed {amount:,} {currency} minor units at source in the selected witness.")
            lines.append(f"One verified path follows {' → '.join(lead['paths'][0][0])}.")
            lines.extend(_review_lines(candidate, result, evidence_id, currency, roles, assessments))

    lines.append("Human review required.")
    return {"schema_version": "1.0.0", "case_id": case_id, "text": " ".join(lines), "evidence_ids": evidence_ids}


def _resolve_witness(response, evidence, evidence_id):
    v1 = response["v1"]
    result = v1["result"]
    record = evidence.get(evidence_id)
    if record is None or record["run_id"] != result["run_id"]:
        raise ValueError("Selected evidence does not resolve to the AFCE run")
    leads = [lead for lead in response["manifest"]["leads"] if lead["evidence"] == record]
    if len(leads) != 1:
        raise ValueError("Selected evidence must resolve to exactly one native witness")
    lead = leads[0]
    currency = lead["support"]["currency"]
    allocations = {item["allocation_id"]: item for item in v1["allocations"]}
    if sorted(allocations) != sorted(result["allocation_ids"]) or len(allocations) != len(v1["allocations"]):
        raise ValueError("AFCE allocation references do not resolve")

    attributed = Counter()
    for allocation in lead["allocations"]:
        if (allocations.get(allocation["allocation_id"]) != allocation
                or allocation["run_id"] != result["run_id"] or allocation["currency"] != currency):
            raise ValueError("Witness allocation is outside the selected AFCE run or currency")
        attributed[allocation["transaction_id"]] += allocation["amount_minor"]

    expected = Counter()
    source_minor = 0
    for transaction_ids, amount in lead["paths"]:
        if len(transaction_ids) < 2 or type(amount) is not int or amount <= 0:
            raise ValueError("Witness path does not support a positive attributed amount")
        source_minor += amount
        for transaction_id in transaction_ids:
            expected[transaction_id] += amount
    if (not source_minor or str(source_minor) != lead["source_minor"]
            or attributed != expected or set(expected) != set(record["transaction_ids"])):
        raise ValueError("Witness paths do not reconcile with source amount, allocations, and evidence")
    return lead, source_minor, currency


def _review_lines(candidate, result, evidence_id, currency, roles, assessments):
    members = set(candidate["account_ids"])
    proposals = {}
    for role in roles:
        account_id = role["account_id"]
        if (role["ring_id"] != candidate["ring_id"] or role["snapshot_id"] != candidate["snapshot_id"]
                or account_id not in members or account_id in proposals):
            raise ValueError("Spectra role does not match the candidate and snapshot")
        proposals[account_id] = role["role"]
    lines = [f"Spectra proposed {role.replace('_', ' ')} for {account_id}."
             for account_id, role in sorted(proposals.items()) if role != "unknown"]
    for row in sorted(assessments, key=lambda item: item["account_id"]):
        account_id = row["account_id"]
        if (row["run_id"] != result["run_id"] or row["currency"] != currency or account_id not in members
                or evidence_id not in row["evidence_ids"]
                or not set(row["evidence_ids"]) <= set(result["evidence_ids"]) or row["review_required"] is not True):
            raise ValueError("Aegis assessment does not match the selected run evidence")
        if proposals.get(account_id) == "bystander":
            lines.append(f"Aegis recorded {row['exposure_minor']:,} {currency} minor units of exposure for {account_id}.")
    return lines
