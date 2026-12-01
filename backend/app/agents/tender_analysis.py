import re
from dataclasses import dataclass
from hashlib import sha256
from typing import Final, Literal, Protocol
from uuid import UUID


@dataclass(frozen=True)
class RequirementCandidate:
    source_document_id: UUID
    category: str
    original_wording: str
    source_page: int
    content_hash: str
    extraction_method: Literal["rule_based", "llm"]


@dataclass(frozen=True)
class AnalysisFinding:
    category: str
    status: str
    message: str


class TenderRequirementInterpreter(Protocol):
    def analyze(
        self,
        page_texts: list[str],
        *,
        source_document_id: UUID,
    ) -> tuple[list[RequirementCandidate], list[AnalysisFinding]]: ...


CATEGORY_PATTERNS: Final[dict[str, tuple[re.Pattern[str], ...]]] = {
    "eligibility": (
        re.compile(r"\beligib(?:le|ility)\b", re.IGNORECASE),
        re.compile(r"\bqualification criteria\b", re.IGNORECASE),
        re.compile(r"\bdisqualif(?:y|ied|ication)\b", re.IGNORECASE),
    ),
    "financial": (
        re.compile(r"\bturnover\b", re.IGNORECASE),
        re.compile(r"\bnet worth\b", re.IGNORECASE),
        re.compile(r"\bfinancial (?:capacity|requirement|criteria|strength)\b", re.IGNORECASE),
        re.compile(r"\bsolvency\b|\bworking capital\b|\bliquid assets\b", re.IGNORECASE),
    ),
    "technical": (
        re.compile(r"\btechnical (?:requirement|specification|capacity|qualification|capability)\b", re.IGNORECASE),
        re.compile(r"\bequipment\b|\bkey personnel\b|\bmanpower\b", re.IGNORECASE),
    ),
    "experience": (
        re.compile(r"\bexperience\b|\bsimilar work\b|\bpast performance\b", re.IGNORECASE),
        re.compile(r"\bcompleted projects?\b|\bwork orders?\b", re.IGNORECASE),
    ),
    "certificate": (
        re.compile(r"\bcertificates?\b|\bcertification\b|\bISO\s*[-:]?\s*\d", re.IGNORECASE),
    ),
    "supporting_document": (
        re.compile(
            r"\bsupporting documents?\b|\bdocumentary evidence\b|\bsubmit copies\b"
            r"|\benclose copies\b|\bdocuments? to be submitted\b",
            re.IGNORECASE,
        ),
    ),
    "deadline": (
        re.compile(
            r"\bsubmission deadline\b|\blast date\b|\bdue date\b|\bclosing date\b"
            r"|\bdeadline\b|\bbid submission\b|\btender submission\b"
            r"|\bsubmit(?:ted)? before\b",
            re.IGNORECASE,
        ),
    ),
}

CATEGORY_LABELS: Final[dict[str, str]] = {
    "eligibility": "Eligibility criteria",
    "financial": "Financial requirements",
    "technical": "Technical requirements",
    "experience": "Experience criteria",
    "certificate": "Required certificates",
    "supporting_document": "Required supporting documents",
    "deadline": "Submission deadlines",
}

_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z“\"(])")


class TenderAnalysisAgent:
    """Source-preserving, rule-based requirement candidate extraction."""

    def analyze(
        self,
        page_texts: list[str],
        *,
        source_document_id: UUID,
    ) -> tuple[list[RequirementCandidate], list[AnalysisFinding]]:
        candidates: list[RequirementCandidate] = []
        seen: set[tuple[str, int, str]] = set()
        found_categories: set[str] = set()

        for source_page, page_text in enumerate(page_texts, start=1):
            for passage in self._passages(page_text):
                matched_categories = [
                    category
                    for category, patterns in CATEGORY_PATTERNS.items()
                    if any(pattern.search(passage) for pattern in patterns)
                ]
                for category in matched_categories:
                    normalized = " ".join(passage.split())
                    dedupe_key = (category, source_page, normalized.casefold())
                    if dedupe_key in seen:
                        continue
                    seen.add(dedupe_key)
                    found_categories.add(category)
                    candidates.append(
                        RequirementCandidate(
                            source_document_id=source_document_id,
                            category=category,
                            original_wording=normalized,
                            source_page=source_page,
                            content_hash=sha256(normalized.encode("utf-8")).hexdigest(),
                            extraction_method="rule_based",
                        )
                    )

        findings = [
            AnalysisFinding(
                category="analysis",
                status="review_required",
                message=(
                    "Rule-based extraction identifies candidate passages only. "
                    "A person must verify their interpretation and completeness."
                ),
            )
        ]
        findings.extend(
            AnalysisFinding(
                category=category,
                status="not_found",
                message=(
                    f"No explicit {label.lower()} were identified by the extraction rules. "
                    "Review the source PDF; no requirement was inferred."
                ),
            )
            for category, label in CATEGORY_LABELS.items()
            if category not in found_categories
        )
        return candidates, findings

    @staticmethod
    def _passages(page_text: str) -> list[str]:
        passages: list[str] = []
        for block in re.split(r"\n\s*\n", page_text):
            normalized = " ".join(line.strip() for line in block.splitlines() if line.strip())
            if not normalized:
                continue
            passages.extend(
                sentence.strip()
                for sentence in _SENTENCE_BOUNDARY.split(normalized)
                if sentence.strip()
            )
        return passages
