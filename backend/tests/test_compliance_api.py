from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.models.company import Company
from app.models.company_evidence import (
    CompanyDocument,
    CompanyEvidence,
    CompanyEvidenceRun,
)
from app.models.job import Job
from app.models.tender import (
    Tender,
    TenderAnalysisRun,
    TenderDocument,
    TenderRequirement,
    TenderRequirementChange,
)


def create_workspace(
    session_factory,
    *,
    evidence_values: list[tuple[str, str]],
    amended_wording: str | None = "Minimum annual turnover shall be INR 1 crore.",
    amendment_source: str | None = None,
) -> tuple[str, str, str, list[str]]:
    company_id = uuid4()
    tender_id = uuid4()
    original_document_id = uuid4()
    original_job_id = uuid4()
    original_run_id = uuid4()
    requirement_id = uuid4()
    evidence_document_id = uuid4()
    evidence_job_id = uuid4()
    evidence_run_id = uuid4()
    company_evidence_ids = [uuid4() for _ in evidence_values]

    with session_factory() as session:
        company = Company(id=company_id, name="Assessment Test Company")
        tender = Tender(id=tender_id, company_id=company_id, title="Turnover tender")
        original_document = TenderDocument(
            id=original_document_id,
            company_id=company_id,
            tender_id=tender_id,
            document_kind="original",
            sequence_number=0,
            original_filename="original.pdf",
            storage_key=f"{company_id}/original.pdf",
            sha256="a" * 64,
            size_bytes=100,
            content_type="application/pdf",
            extraction_status="completed",
            page_count=2,
        )
        original_job = Job(
            id=original_job_id,
            company_id=company_id,
            job_type="tender_analysis",
            status="completed",
            payload={},
            idempotency_key=f"original-{original_job_id}",
        )
        original_run = TenderAnalysisRun(
            id=original_run_id,
            company_id=company_id,
            tender_id=tender_id,
            document_id=original_document_id,
            job_id=original_job_id,
            status="completed",
            findings=[],
            page_count=2,
            review_required=False,
        )
        requirement = TenderRequirement(
            id=requirement_id,
            company_id=company_id,
            tender_id=tender_id,
            document_id=original_document_id,
            analysis_run_id=original_run_id,
            category="financial",
            original_wording="Minimum annual turnover shall be INR 50 lakh.",
            source_page=2,
            content_hash="b" * 64,
            extraction_method="rule_based",
            review_status="approved",
        )
        evidence_document = CompanyDocument(
            id=evidence_document_id,
            company_id=company_id,
            original_filename="company-financials.pdf",
            storage_key=f"{company_id}/company-financials.pdf",
            sha256="c" * 64,
            size_bytes=100,
            content_type="application/pdf",
            extraction_status="completed",
            page_count=1,
        )
        evidence_job = Job(
            id=evidence_job_id,
            company_id=company_id,
            job_type="company_evidence",
            status="completed",
            payload={},
            idempotency_key=f"evidence-{evidence_job_id}",
        )
        evidence_run = CompanyEvidenceRun(
            id=evidence_run_id,
            company_id=company_id,
            document_id=evidence_document_id,
            job_id=evidence_job_id,
            status="completed",
            evidence_count=len(evidence_values),
            page_count=1,
        )
        session.add_all(
            [
                company,
                tender,
                original_document,
                original_job,
                evidence_document,
                evidence_job,
            ]
        )
        session.flush()
        session.add(original_run)
        session.flush()
        session.add_all([requirement, evidence_run])
        session.flush()
        for evidence_id, (review_status, value) in zip(
            company_evidence_ids,
            evidence_values,
            strict=True,
        ):
            session.add(
                CompanyEvidence(
                    id=evidence_id,
                    company_id=company_id,
                    document_id=evidence_document_id,
                    run_id=evidence_run_id,
                    category="financial",
                    extracted_value=value,
                    financial_year="2024-25",
                    source_wording=value,
                    source_page=1,
                    extraction_status="explicit",
                    content_hash=str(evidence_id).replace("-", "") * 2,
                    review_status=review_status,
                )
            )
        if amended_wording is not None:
            corrigendum_document_id = uuid4()
            corrigendum_job_id = uuid4()
            corrigendum_run_id = uuid4()
            source_wording = amendment_source or amended_wording
            session.add_all(
                [
                    TenderDocument(
                        id=corrigendum_document_id,
                        company_id=company_id,
                        tender_id=tender_id,
                        document_kind="corrigendum",
                        sequence_number=1,
                        original_filename="corrigendum.pdf",
                        storage_key=f"{company_id}/corrigendum.pdf",
                        sha256="d" * 64,
                        size_bytes=100,
                        content_type="application/pdf",
                        extraction_status="completed",
                        page_count=1,
                    ),
                    Job(
                        id=corrigendum_job_id,
                        company_id=company_id,
                        job_type="corrigendum_analysis",
                        status="completed",
                        payload={},
                        idempotency_key=f"corrigendum-{corrigendum_job_id}",
                    ),
                ]
            )
            session.flush()
            session.add(
                TenderAnalysisRun(
                    id=corrigendum_run_id,
                    company_id=company_id,
                    tender_id=tender_id,
                    document_id=corrigendum_document_id,
                    job_id=corrigendum_job_id,
                    status="completed",
                    findings=[],
                    page_count=1,
                    review_required=False,
                )
            )
            session.flush()
            session.add(
                TenderRequirementChange(
                    id=uuid4(),
                    company_id=company_id,
                    tender_id=tender_id,
                    corrigendum_document_id=corrigendum_document_id,
                    analysis_run_id=corrigendum_run_id,
                    category="financial",
                    change_type="modified",
                    lineage_id=requirement_id,
                    baseline_requirement_id=requirement_id,
                    baseline_change_id=None,
                    original_wording=requirement.original_wording,
                    original_source_document_id=original_document_id,
                    original_source_page=2,
                    amended_wording=amended_wording,
                    source_wording=source_wording,
                    source_page=1,
                    change_key="e" * 64,
                    review_status="approved",
                )
            )
        session.commit()

    return (
        str(company_id),
        str(tender_id),
        str(evidence_document_id),
        [str(evidence_id) for evidence_id in company_evidence_ids],
    )


def test_assessment_uses_latest_approved_amendment_and_only_approved_evidence(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, _, evidence_ids = create_workspace(
        session_factory,
        evidence_values=[
            ("approved", "Annual turnover INR 75 lakh"),
            ("pending", "Annual turnover INR 99 crore"),
            ("rejected", "Annual turnover INR 200 crore"),
        ],
    )
    path = f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments"

    first = client.post(path)
    assert first.status_code == 201
    first_body = first.json()
    first_result = first_body["results"][0]
    assert first_body["outcome"] == "non_compliant"
    assert first_result["requirement_wording"] == "Minimum annual turnover shall be INR 1 crore."
    assert first_result["requirement_source_document"] == "corrigendum.pdf"
    assert [item["evidence_id"] for item in first_result["evidence_considered"]] == [
        evidence_ids[0]
    ]

    second = client.post(path)
    assert second.status_code == 201
    assert second.json()["outcome"] == "non_compliant"
    assert [item["evidence_id"] for item in second.json()["results"][0]["evidence_considered"]] == [
        evidence_ids[0]
    ]
    original = client.get(f"{path}/{first_body['id']}")
    assert original.status_code == 200
    assert original.json()["results"][0]["evidence_considered"][0]["value"] == (
        "Annual turnover INR 75 lakh"
    )
    history = client.get(path)
    assert history.status_code == 200
    assert len(history.json()) == 2


def test_unsupported_approved_amendment_is_excluded_from_latest_requirements(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, _, _ = create_workspace(
        session_factory,
        evidence_values=[("approved", "Annual turnover INR 75 lakh")],
        amended_wording=(
            "Minimum annual turnover shall be INR 1 crore and submit a GST certificate."
        ),
        amendment_source="Minimum annual turnover shall be INR 1 crore.",
    )
    result = client.post(
        f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments"
    )

    assert result.status_code == 201
    item = result.json()["results"][0]
    assert item["outcome"] == "compliant"
    assert item["requirement_wording"] == "Minimum annual turnover shall be INR 50 lakh."
    assert item["source_support_status"] == "verified"
    assert [entry["value"] for entry in item["evidence_considered"]] == [
        "Annual turnover INR 75 lakh"
    ]


def test_assessment_is_scoped_to_company_and_tender(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, _, _ = create_workspace(
        session_factory,
        evidence_values=[],
        amended_wording=None,
    )
    path = f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments"
    created = client.post(path)
    assert created.status_code == 201

    other_company_path = path.replace(company_id, str(uuid4()))
    assert client.get(other_company_path).status_code == 404
    assert client.get(f"{other_company_path}/{created.json()['id']}").status_code == 404


def test_unsupported_approved_evidence_blocks_assessment_without_history(
    client: TestClient,
    session_factory,
) -> None:
    company_id, tender_id, _, evidence_ids = create_workspace(
        session_factory,
        evidence_values=[("approved", "Annual turnover INR 75 lakh")],
        amended_wording=None,
    )
    with session_factory() as session:
        evidence = session.get(CompanyEvidence, UUID(evidence_ids[0]))
        assert evidence is not None
        evidence.reviewed_value = "Annual turnover INR 10 crore"
        session.commit()

    path = f"/api/v1/companies/{company_id}/tenders/{tender_id}/assessments"
    response = client.post(path)
    assert response.status_code == 409
    assert response.json()["code"] == "unsupported_approved_evidence"
    assert client.get(path).json() == []
