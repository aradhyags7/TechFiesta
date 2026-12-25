"""Preliminary, review-only Aegis assessments for synthetic snapshots."""

from dataclasses import dataclass, field
from typing import Literal

from ..spectra.pipeline import SpectraResult
from ..spectra.role_rules import RoleEvidence
from .exposure import Exposure
from .legitimate_behavior import Behavior, compute_behavior


Outlook = Literal["possible_bystander", "possible_participant", "uncertain"]
LOW_EXPOSURE_PERCENT = 5
HIGH_EXPOSURE_PERCENT = 50
STRUCTURAL_ROLES = {"collector", "consolidator", "distributor", "coordinator"}


@dataclass(frozen=True)
class AssessmentIndicator:
    code: str
    text: str


@dataclass(frozen=True)
class Assessment:
    behavior: Behavior
    role_evidence: RoleEvidence
    as_of: str
    outlook: Outlook
    reasons: tuple[str, ...]
    uncertainties: tuple[str, ...]
    coded_reasons: tuple[AssessmentIndicator, ...] = ()
    coded_uncertainties: tuple[AssessmentIndicator, ...] = ()
    review_required: Literal[True] = field(default=True, init=False)

    @property
    def exposure(self) -> Exposure:
        return self.behavior.participation.exposure


def _outlook(
    behavior: Behavior, role: RoleEvidence, established: bool
) -> tuple[Outlook, AssessmentIndicator]:
    participation = behavior.participation
    exposure = participation.exposure
    if exposure.budget_exhausted:
        return "uncertain", AssessmentIndicator(
            "incomplete_reconstruction", "Reconstruction stopped early. Attribution may be incomplete."
        )
    incoming = exposure.observed_incoming_minor
    if not incoming:
        return "uncertain", AssessmentIndicator("no_observed_inflow", "No observed inflow to measure exposure.")

    # Compare integer amounts to avoid rounding near the fixture thresholds.
    attributed = exposure.exposure_minor
    repeated = participation.repeated_attributed_counterparty_count
    rapid = participation.rapid_forwarded_minor
    supported = (
        role.role == "pass_through" and rapid is not None and rapid * 2 >= attributed
    ) or (role.role in STRUCTURAL_ROLES and repeated > 0)
    if supported and established:
        return "uncertain", AssessmentIndicator(
            "conflicting_participation_and_receipts", "Participation indicators overlap established receipt patterns."
        )
    if supported and attributed * 100 >= incoming * HIGH_EXPOSURE_PERCENT:
        return "possible_participant", (
            AssessmentIndicator(
                "high_exposure_rapid_forwarding", "High exposure coincides with verified rapid forwarding."
            )
            if role.role == "pass_through"
            else AssessmentIndicator(
                "high_exposure_repeated_attribution",
                "High exposure coincides with repeated attribution and a structural role.",
            )
        )

    incoming_ids = set(exposure.incoming_transaction_ids)
    attributed_outflow = any(
        tx_id not in incoming_ids
        for interaction in participation.interactions
        for tx_id in interaction.attributed_transaction_ids
    )
    outside = len(behavior.payers_outside_flow)
    if (
        attributed * 100 <= incoming * LOW_EXPOSURE_PERCENT
        and established
        and outside >= 2
        and len(behavior.current_payers) == outside + 1
        and role.role in {"bystander", "unknown"}
        and not repeated
        and not attributed_outflow
        and not participation.subsequent_payment_ids
    ):
        return "possible_bystander", AssessmentIndicator(
            "low_exposure_established_receipts", "Low exposure with established receipts and one flow-linked payer."
        )
    return "uncertain", AssessmentIndicator(
        "insufficient_evidence", "The evidence does not support either preliminary assessment."
    )


def _assess(
    behavior: Behavior, role: RoleEvidence, as_of: str, conflicting_roles: bool
) -> Assessment:
    participation = behavior.participation
    exposure = participation.exposure
    rapid = participation.rapid_forwarded_minor
    continuing = any(
        payment.destination_account_id == exposure.account_id and payment.continuation_ids
        for payment in behavior.recurring_payments
    )
    established = behavior.merchant_like_history is True or continuing
    outlook, explanation = _outlook(behavior, role, established)
    reasons = [
        AssessmentIndicator(
            "counterparty_attribution", f"{len(participation.interactions)} distinct counterparties, "
            f"{participation.repeated_attributed_counterparty_count} with repeated attribution.",
        ),
        AssessmentIndicator(
            "payers_outside_flow", f"{len(behavior.payers_outside_flow)} of {len(behavior.current_payers)} "
            "current payers outside this flow.",
        ),
        AssessmentIndicator(
            "historical_receipts", f"{len(behavior.historical_payers)} historical payers across "
            f"{behavior.historical_receipt_days} receipt dates.",
        ),
    ]
    uncertainties = []
    if exposure.observed_incoming_minor:
        reasons.append(AssessmentIndicator(
            "attributed_inflow", f"Attributed inflow was {exposure.exposure_minor} of "
            f"{exposure.observed_incoming_minor} minor units.",
        ))
    if continuing:
        reasons.append(AssessmentIndicator(
            "recurring_receipts", "An established recurring receipt continued during review."
        ))
    if behavior.merchant_like_history is None:
        uncertainties.append(AssessmentIndicator(
            "sparse_receipt_history", "Too few receipt dates to assess merchant-like history."
        ))
    if rapid is None:
        uncertainties.append(AssessmentIndicator(
            "forwarding_unknown", "No verified forwarding links. Forwarding is unknown."
        ))
    else:
        reasons.append(AssessmentIndicator(
            "verified_rapid_forwarding", f"Verified rapid forwarding covered {rapid} minor units."
        ))
    if participation.subsequent_payment_ids:
        reasons.append(AssessmentIndicator(
            "later_payments", f"{len(participation.subsequent_payment_ids)} later payments observed."
        ))
    if conflicting_roles:
        uncertainties.append(AssessmentIndicator("conflicting_roles", "Spectra roles differ across runs or currencies."))
    if role.role == "unknown":
        uncertainties.append(AssessmentIndicator("unknown_role", f"Spectra role unknown. {role.reason}"))
    else:
        reasons.append(AssessmentIndicator("spectra_role", f"Spectra proposed {role.role}. {role.reason}"))
    if outlook == "uncertain":
        uncertainties.append(explanation)
    else:
        reasons.append(explanation)

    return Assessment(
        behavior, role, as_of, outlook,
        tuple(item.text for item in reasons), tuple(item.text for item in uncertainties),
        coded_reasons=tuple(reasons), coded_uncertainties=tuple(uncertainties),
    )


def assess_accounts(spectra: SpectraResult) -> tuple[Assessment, ...]:
    """Keep each account's alternative reconstructions and currencies separate."""
    roles = {
        (account, entry.run_id, entry.currency): entry
        for account, proposal in spectra.proposals.items()
        for entry in proposal.evidence
    }
    conflicts = {
        account for account, proposal in spectra.proposals.items()
        if len({entry.role for entry in proposal.evidence}) > 1
    }
    rows = []
    for behavior in compute_behavior(spectra):
        exposure = behavior.participation.exposure
        account = exposure.account_id
        role = roles[account, exposure.run_id, exposure.currency]
        rows.append(_assess(behavior, role, spectra.inputs.as_of, account in conflicts))
    return tuple(rows)
