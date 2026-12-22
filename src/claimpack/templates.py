"""Claim templates defining required evidence categories and dispute framing."""

from __future__ import annotations

from dataclasses import dataclass

from .models import ClaimType


@dataclass(frozen=True)
class ClaimTemplate:
    claim_type: ClaimType
    display_name: str
    required_categories: tuple[str, ...]
    recommended_categories: tuple[str, ...]
    require_reference_match: bool
    letter_subject: str
    letter_intro: str


TEMPLATES: dict[ClaimType, ClaimTemplate] = {
    ClaimType.AIRLINE_DELAY: ClaimTemplate(
        claim_type=ClaimType.AIRLINE_DELAY,
        display_name="Airline Delay / Cancellation Reimbursement",
        required_categories=("booking_confirmation", "delay_notice", "receipt"),
        recommended_categories=("boarding_pass",),
        require_reference_match=True,
        letter_subject="Formal Reimbursement Claim for Flight Delay / Disruption",
        letter_intro=(
            "I am writing to formally request reimbursement for out-of-pocket expenses "
            "incurred due to the documented flight delay/disruption."
        ),
    ),
    ClaimType.WARRANTY_CLAIM: ClaimTemplate(
        claim_type=ClaimType.WARRANTY_CLAIM,
        display_name="Product Warranty & Repair/Replacement Claim",
        required_categories=("invoice", "correspondence"),
        recommended_categories=("warranty_card",),
        require_reference_match=False,
        letter_subject="Formal Warranty Claim Request",
        letter_intro=(
            "I am submitting a formal warranty claim for the product purchased under the "
            "attached proof of purchase, which remains within its active warranty period."
        ),
    ),
    ClaimType.SECURITY_DEPOSIT: ClaimTemplate(
        claim_type=ClaimType.SECURITY_DEPOSIT,
        display_name="Rental Security Deposit Dispute",
        required_categories=("lease_agreement", "notice", "receipt"),
        recommended_categories=("inspection_report",),
        require_reference_match=False,
        letter_subject="Formal Request for Return of Security Deposit",
        letter_intro=(
            "I am writing to formally dispute the deductions from my security deposit and "
            "request the prompt return of the remaining balance supported by the attached records."
        ),
    ),
    ClaimType.CHARGEBACK: ClaimTemplate(
        claim_type=ClaimType.CHARGEBACK,
        display_name="Card Chargeback / Merchant Dispute",
        required_categories=("invoice", "correspondence"),
        recommended_categories=("cancellation_notice",),
        require_reference_match=True,
        letter_subject="Formal Transaction Dispute & Chargeback Evidence Packet",
        letter_intro=(
            "I am submitting the attached evidence packet in support of a transaction dispute "
            "after attempting to resolve the matter directly with the merchant."
        ),
    ),
}


def get_template(claim_type: ClaimType) -> ClaimTemplate:
    return TEMPLATES[claim_type]
