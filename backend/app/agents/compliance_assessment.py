import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID

AssessmentOutcome = Literal[
    "compliant",
    "partially_compliant",
    "non_compliant",
    "insufficient_evidence",
    "requires_review",
]

_MONEY_PATTERN = re.compile(
    r"(?<![\w.])(?P<currency>₹|INR\b|Rs\.?\b)?\s*"
    r"(?P<amount>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>crores?|cr|lakhs?|lacs?|lac)?\b",
    re.IGNORECASE,
)
_FINANCIAL_YEAR_PATTERN = re.compile(
    r"\b(?:FY|financial year)\s*:?\s*(20\d{2}[-/\u2013]\d{2,4})\b",
    re.IGNORECASE,
)
_MINIMUM_PATTERN = re.compile(
    r"\b(?:minimum(?: of)?|at least|not (?:be )?less than|not below|no less than|or more)\b",
    re.IGNORECASE,
)
_YEAR_THRESHOLD_PATTERN = re.compile(
    r"\b(?:minimum(?: of)?|at least|not (?:be )?less than)\s+"
    r"(\d+(?:\.\d+)?)\s+years?\b",
    re.IGNORECASE,
)
_YEARS_VALUE_PATTERN = re.compile(r"(?<!\w)(\d+(?:\.\d+)?)\s+years?\b", re.IGNORECASE)
_PERIOD_COUNT_PATTERN = re.compile(
    r"\b(?:previous|preceding|past|last)\s+(\d+)\s+"
    r"(?:financial\s+)?years?\b",
    re.IGNORECASE,
)
_TURNOVER_CONTEXT_PATTERN = re.compile(r"\b(?:annual\s+)?turnover\b|\bannual revenue\b", re.IGNORECASE)
_BUSINESS_EXPERIENCE_PATTERN = re.compile(
    r"\b(?:years? of business experience|business experience|years? in business|"
    r"operating for)\b",
    re.IGNORECASE,
)
_NON_INR_PATTERN = re.compile(
    r"(?:\b(?:USD|EUR|GBP|dollars?|euros?|pounds?)\b|[$€£])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AssessmentRequirement:
    version_id: UUID
    version_kind: Literal["requirement", "change"]
    lineage_id: UUID
    category: str
    wording: str
    source_document: str
    source_page: int
    source_wording: str
    source_supported: bool


@dataclass(frozen=True)
class AssessmentEvidence:
    id: UUID
    category: str
    value: str
    financial_year: str | None
    validity_period: str | None
    source_wording: str
    source_document: str
    source_page: int
    extraction_status: Literal["explicit", "uncertain"]


@dataclass(frozen=True)
class EvidenceComparison:
    outcome: AssessmentOutcome
    comparison: str
    explanation: str
    evidence_considered: tuple[AssessmentEvidence, ...]


@dataclass(frozen=True)
class _Money:
    amount: Decimal
    original: str


def assess_requirement(
    requirement: AssessmentRequirement,
    approved_evidence: list[AssessmentEvidence],
) -> EvidenceComparison:
    category_evidence = tuple(
        item for item in approved_evidence if item.category == requirement.category
    )
    if not requirement.source_supported:
        return EvidenceComparison(
            outcome="requires_review",
            comparison=(
                f"The approved wording is not fully contained in the cited source passage "
                f"({requirement.source_document}, page {requirement.source_page})."
            ),
            explanation=(
                "The tender requirement has insufficient source support. Company evidence "
                "was not used for a compliance decision; review the cited tender passage."
            ),
            evidence_considered=(),
        )
    if not category_evidence:
        return EvidenceComparison(
            outcome="insufficient_evidence",
            comparison="No approved company evidence is available for this requirement category.",
            explanation=(
                "Pending and rejected company evidence is excluded. Approve relevant evidence "
                "before this requirement can be assessed."
            ),
            evidence_considered=(),
        )
    if any(item.extraction_status != "explicit" for item in category_evidence):
        return EvidenceComparison(
            outcome="requires_review",
            comparison="At least one matching approved evidence item is marked uncertain.",
            explanation=(
                "The evidence interpretation is uncertain, so deterministic comparison is "
                "not reliable. Human review is required."
            ),
            evidence_considered=category_evidence,
        )

    if requirement.category == "financial":
        return _assess_financial_requirement(requirement, category_evidence)
    if requirement.category == "experience":
        years_threshold = _YEAR_THRESHOLD_PATTERN.search(requirement.wording)
        if years_threshold and _BUSINESS_EXPERIENCE_PATTERN.search(requirement.wording):
            return _assess_years_requirement(
                requirement,
                category_evidence,
                Decimal(years_threshold.group(1)),
            )

    return EvidenceComparison(
        outcome="requires_review",
        comparison=(
            "Approved evidence exists, but this requirement cannot be compared safely by "
            "the available deterministic rules."
        ),
        explanation=(
            "No automated semantic match was assumed. A reviewer must compare the cited "
            "requirement and evidence."
        ),
        evidence_considered=category_evidence,
    )


def aggregate_outcomes(outcomes: list[AssessmentOutcome]) -> AssessmentOutcome:
    if not outcomes:
        return "insufficient_evidence"
    if "requires_review" in outcomes:
        return "requires_review"
    if "non_compliant" in outcomes:
        return "non_compliant"
    if all(outcome == "compliant" for outcome in outcomes):
        return "compliant"
    if "partially_compliant" in outcomes:
        return "partially_compliant"
    if "compliant" in outcomes and "insufficient_evidence" in outcomes:
        return "partially_compliant"
    return "insufficient_evidence"


def _assess_financial_requirement(
    requirement: AssessmentRequirement,
    evidence: tuple[AssessmentEvidence, ...],
) -> EvidenceComparison:
    wording = requirement.wording
    if (
        not _MINIMUM_PATTERN.search(wording)
        or "turnover" not in wording.casefold()
        or _NON_INR_PATTERN.search(wording)
        or any(
            _NON_INR_PATTERN.search(item.value)
            or _NON_INR_PATTERN.search(item.source_wording)
            for item in evidence
        )
        or any(
            not _TURNOVER_CONTEXT_PATTERN.search(item.value)
            and not _TURNOVER_CONTEXT_PATTERN.search(item.source_wording)
            for item in evidence
        )
        or re.search(r"\b(?:average|cumulative|aggregate)\b", wording, re.IGNORECASE)
    ):
        return EvidenceComparison(
            outcome="requires_review",
            comparison="The financial rule or currency is ambiguous.",
            explanation=(
                "The requirement is not an unambiguous INR minimum annual-turnover threshold "
                "supported by the deterministic comparison rule."
            ),
            evidence_considered=evidence,
        )

    requirement_amounts = _parse_money(wording)
    if len(requirement_amounts) != 1:
        return EvidenceComparison(
            outcome="requires_review",
            comparison="The requirement does not contain exactly one supported INR threshold.",
            explanation="A reviewer must clarify the financial condition before comparison.",
            evidence_considered=evidence,
        )
    evidence_amounts = [
        (item, money)
        for item in evidence
        for money in _parse_money(item.value)
    ]
    if not evidence_amounts:
        return EvidenceComparison(
            outcome="requires_review",
            comparison="Approved financial evidence contains no deterministically parseable amount.",
            explanation="A reviewer must interpret the cited financial evidence.",
            evidence_considered=evidence,
        )

    by_year: dict[str, set[Decimal]] = {}
    unlabelled_amounts: set[Decimal] = set()
    for item, money in evidence_amounts:
        year = item.financial_year or _financial_year(item.source_wording)
        if year:
            by_year.setdefault(year, set()).add(money.amount)
        else:
            unlabelled_amounts.add(money.amount)
    if any(len(amounts) > 1 for amounts in by_year.values()):
        return EvidenceComparison(
            outcome="requires_review",
            comparison="Approved evidence contains conflicting turnover values for a financial year.",
            explanation="Conflicting evidence must be resolved by a human reviewer.",
            evidence_considered=evidence,
        )
    if len(unlabelled_amounts) > 1:
        return EvidenceComparison(
            outcome="requires_review",
            comparison="Unlabelled financial evidence contains differing turnover values.",
            explanation=(
                "The evidence does not establish whether the values refer to different "
                "financial years, so a reviewer must resolve the conflict."
            ),
            evidence_considered=evidence,
        )

    threshold = requirement_amounts[0]
    required_years_match = _PERIOD_COUNT_PATTERN.search(wording)
    if required_years_match and len(by_year) < int(required_years_match.group(1)):
        if any(money.amount < threshold.amount for _, money in evidence_amounts):
            return _financial_result(
                "non_compliant",
                evidence,
                threshold,
                evidence_amounts,
            )
        return EvidenceComparison(
            outcome="insufficient_evidence",
            comparison=(
                f"Only {len(by_year)} distinct financial years are supported; "
                f"{required_years_match.group(1)} are required."
            ),
            explanation=(
                "The available approved turnover evidence meets the threshold, but does not "
                "cover the full period stated in the requirement."
            ),
            evidence_considered=evidence,
        )
    outcome: AssessmentOutcome = (
        "non_compliant"
        if any(money.amount < threshold.amount for _, money in evidence_amounts)
        else "compliant"
    )
    return _financial_result(outcome, evidence, threshold, evidence_amounts)


def _financial_result(
    outcome: AssessmentOutcome,
    evidence: tuple[AssessmentEvidence, ...],
    threshold: _Money,
    evidence_amounts: list[tuple[AssessmentEvidence, _Money]],
) -> EvidenceComparison:
    comparisons = "; ".join(
        f"{item.value} from {item.source_document}, page {item.source_page} "
        f"({'meets' if money.amount >= threshold.amount else 'is below'} "
        f"{threshold.original})"
        for item, money in evidence_amounts
    )
    explanation = (
        "Each approved turnover amount was converted to INR and compared with the "
        "minimum stated in the tender."
        if outcome != "non_compliant"
        else "At least one supported approved turnover amount is below the tender minimum."
    )
    return EvidenceComparison(
        outcome=outcome,
        comparison=comparisons,
        explanation=explanation,
        evidence_considered=evidence,
    )


def _assess_years_requirement(
    requirement: AssessmentRequirement,
    evidence: tuple[AssessmentEvidence, ...],
    threshold: Decimal,
) -> EvidenceComparison:
    if any(not _BUSINESS_EXPERIENCE_PATTERN.search(item.value) for item in evidence):
        return EvidenceComparison(
            outcome="requires_review",
            comparison="The evidence does not explicitly describe years of business experience.",
            explanation=(
                "The tender's business-experience measure cannot be matched to the provided "
                "evidence wording."
            ),
            evidence_considered=evidence,
        )
    values = [
        (item, Decimal(match.group(1)))
        for item in evidence
        if (match := _YEARS_VALUE_PATTERN.search(item.value))
    ]
    if not values:
        return EvidenceComparison(
            outcome="requires_review",
            comparison="Approved experience evidence has no deterministically parseable duration.",
            explanation="A reviewer must interpret the cited experience evidence.",
            evidence_considered=evidence,
        )
    if len({value for _, value in values}) > 1:
        return EvidenceComparison(
            outcome="requires_review",
            comparison="Approved evidence reports conflicting years of experience.",
            explanation="Conflicting experience evidence must be resolved by a human reviewer.",
            evidence_considered=evidence,
        )
    actual = values[0][1]
    if actual >= threshold:
        outcome: AssessmentOutcome = "compliant"
    elif actual > 0:
        outcome = "partially_compliant"
    else:
        outcome = "non_compliant"
    return EvidenceComparison(
        outcome=outcome,
        comparison=(
            f"{actual} years of experience is compared with the required "
            f"{threshold} years."
        ),
        explanation=(
            "The supported duration is at least the stated minimum."
            if outcome == "compliant"
            else (
                "Some experience is supported, but it is below the stated minimum."
                if outcome == "partially_compliant"
                else "The supported duration is below the stated minimum."
            )
        ),
        evidence_considered=evidence,
    )


def _parse_money(text: str) -> list[_Money]:
    matches: list[_Money] = []
    for match in _MONEY_PATTERN.finditer(text):
        currency = match.group("currency")
        unit = (match.group("unit") or "").casefold()
        if not currency and not unit:
            continue
        try:
            amount = Decimal(match.group("amount").replace(",", ""))
        except InvalidOperation:
            continue
        if unit in {"lakh", "lakhs", "lac", "lacs"}:
            amount *= Decimal(100_000)
        elif unit in {"crore", "crores", "cr"}:
            amount *= Decimal(10_000_000)
        matches.append(_Money(amount=amount, original=match.group(0).strip()))
    return matches


def _financial_year(text: str) -> str | None:
    match = _FINANCIAL_YEAR_PATTERN.search(text)
    return match.group(1) if match else None
