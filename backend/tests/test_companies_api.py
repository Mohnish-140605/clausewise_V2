from uuid import UUID


def test_create_and_retrieve_company(client) -> None:
    response = client.post(
        "/api/v1/companies",
        json={
            "name": "ClauseWise Demo Ltd",
            "industry": "Technology",
            "registration_number": "CW-001",
            "website": "https://example.com",
        },
    )
    assert response.status_code == 201
    created = response.json()
    assert created["name"] == "ClauseWise Demo Ltd"
    company_id = UUID(created["id"])

    retrieved = client.get(f"/api/v1/companies/{company_id}")
    assert retrieved.status_code == 200
    assert retrieved.json()["id"] == str(company_id)


def test_company_validation_and_not_found_use_problem_responses(client) -> None:
    invalid = client.post("/api/v1/companies", json={"name": "  "})
    assert invalid.status_code == 422
    assert invalid.headers["content-type"].startswith("application/problem+json")
    assert invalid.json()["code"] == "validation_error"
    assert invalid.json()["errors"]

    missing = client.get("/api/v1/companies/00000000-0000-0000-0000-000000000001")
    assert missing.status_code == 404
    assert missing.json()["code"] == "company_not_found"


def test_health_response_echoes_safe_request_id(client) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "phase2-test"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-request-id"] == "phase2-test"


def test_company_list_returns_created_companies(client) -> None:
    client.post("/api/v1/companies", json={"name": "First Company"})
    client.post("/api/v1/companies", json={"name": "Second Company"})

    response = client.get("/api/v1/companies")
    assert response.status_code == 200
    assert [company["name"] for company in response.json()] == [
        "First Company",
        "Second Company",
    ]
