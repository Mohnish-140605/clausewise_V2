def test_unauthenticated_requests_are_rejected(unauthenticated_client) -> None:
    response = unauthenticated_client.get("/api/v1/companies")
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_otp_login_does_not_claim_legacy_company_and_supports_logout(
    unauthenticated_client,
    session_factory,
) -> None:
    from app.models.company import Company

    with session_factory() as session:
        legacy = Company(name="Legacy Infra Ltd", industry="Construction")
        session.add(legacy)
        session.commit()
        legacy_id = str(legacy.id)

    otp_response = unauthenticated_client.post(
        "/api/v1/auth/request-otp",
        json={"email": "rohan@acmeinfra.in"},
    )
    assert otp_response.status_code == 200
    otp_data = otp_response.json()
    assert otp_data["email"] == "rohan@acmeinfra.in"
    code = otp_data["dev_otp_code"]
    assert len(code) == 6

    wrong_verify = unauthenticated_client.post(
        "/api/v1/auth/verify-otp",
        json={"email": "rohan@acmeinfra.in", "code": "000000" if code != "000000" else "111111"},
    )
    assert wrong_verify.status_code == 401

    verify_response = unauthenticated_client.post(
        "/api/v1/auth/verify-otp",
        json={
            "email": "rohan@acmeinfra.in",
            "code": code,
            "full_name": "Rohan Deshmukh",
        },
    )
    assert verify_response.status_code == 200
    auth_payload = verify_response.json()
    token = auth_payload["access_token"]
    assert auth_payload["user"]["full_name"] == "Rohan Deshmukh"
    assert auth_payload["memberships"] == []
    forbidden = unauthenticated_client.get(
        f"/api/v1/companies/{legacy_id}", headers={"Authorization": f"Bearer {token}"}
    )
    assert forbidden.status_code == 403

    headers = {"Authorization": f"Bearer {token}"}
    me_response = unauthenticated_client.get("/api/v1/auth/me", headers=headers)
    assert me_response.status_code == 200
    assert me_response.json()["user"]["email"] == "rohan@acmeinfra.in"

    logout_response = unauthenticated_client.post("/api/v1/auth/logout", headers=headers)
    assert logout_response.status_code == 204

    after_logout = unauthenticated_client.get("/api/v1/auth/me", headers=headers)
    assert after_logout.status_code == 401


def test_cross_company_access_is_forbidden_and_member_roles_work(
    unauthenticated_client,
) -> None:
    # User 1 signs in and creates a company
    code1 = unauthenticated_client.post(
        "/api/v1/auth/request-otp", json={"email": "owner@acmeinfra.in"}
    ).json()["dev_otp_code"]
    token1 = unauthenticated_client.post(
        "/api/v1/auth/verify-otp", json={"email": "owner@acmeinfra.in", "code": code1}
    ).json()["access_token"]
    headers1 = {"Authorization": f"Bearer {token1}"}

    company = unauthenticated_client.post(
        "/api/v1/companies",
        json={"name": "Acme Infrastructure Ltd.", "industry": "Construction"},
        headers=headers1,
    ).json()
    company_id = company["id"]

    # User 2 signs in without membership
    code2 = unauthenticated_client.post(
        "/api/v1/auth/request-otp", json={"email": "reviewer@acmeinfra.in"}
    ).json()["dev_otp_code"]
    token2 = unauthenticated_client.post(
        "/api/v1/auth/verify-otp", json={"email": "reviewer@acmeinfra.in", "code": code2}
    ).json()["access_token"]
    headers2 = {"Authorization": f"Bearer {token2}"}

    forbidden = unauthenticated_client.get(f"/api/v1/companies/{company_id}", headers=headers2)
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "forbidden"

    # User 1 adds User 2 as reviewer
    added = unauthenticated_client.post(
        f"/api/v1/companies/{company_id}/members",
        json={"email": "reviewer@acmeinfra.in", "full_name": "Priya Nair", "role": "reviewer"},
        headers=headers1,
    )
    assert added.status_code == 201
    assert added.json()["role"] == "reviewer"

    allowed = unauthenticated_client.get(f"/api/v1/companies/{company_id}", headers=headers2)
    assert allowed.status_code == 200
    assert allowed.json()["name"] == "Acme Infrastructure Ltd."

    viewer = unauthenticated_client.post(
        f"/api/v1/companies/{company_id}/members",
        json={"email": "viewer@acmeinfra.in", "role": "viewer"},
        headers=headers1,
    )
    assert viewer.status_code == 201
    viewer_code = unauthenticated_client.post(
        "/api/v1/auth/request-otp", json={"email": "viewer@acmeinfra.in"}
    ).json()["dev_otp_code"]
    viewer_token = unauthenticated_client.post(
        "/api/v1/auth/verify-otp",
        json={"email": "viewer@acmeinfra.in", "code": viewer_code},
    ).json()["access_token"]
    viewer_headers = {"Authorization": f"Bearer {viewer_token}"}
    assert unauthenticated_client.get(
        f"/api/v1/companies/{company_id}/tenders", headers=viewer_headers
    ).status_code == 200
    denied_write = unauthenticated_client.post(
        f"/api/v1/companies/{company_id}/tenders",
        json={"title": "Viewer cannot create"},
        headers=viewer_headers,
    )
    assert denied_write.status_code == 403


def test_otp_resend_cooldown_and_production_auth_configuration(unauthenticated_client):
    requested = unauthenticated_client.post(
        "/api/v1/auth/request-otp", json={"email": "secure@acmeinfra.in"}
    )
    assert requested.status_code == 200
    limited = unauthenticated_client.post(
        "/api/v1/auth/request-otp", json={"email": "secure@acmeinfra.in"}
    )
    assert limited.status_code == 429

    from pydantic import ValidationError
    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            environment="production",
            auth_secret_key="weak",
            auth_expose_dev_otp=True,
        )
import pytest



def test_google_oauth_config_login_and_callback_flow(
    session_factory,
    app_settings_for_tests,
) -> None:
    import json
    from unittest.mock import patch
    from urllib.parse import parse_qs, urlparse
    from fastapi.testclient import TestClient
    from app.main import create_app

    class _FakeResp:
        def __init__(self, payload: dict[str, object]) -> None:
            self._bytes = json.dumps(payload).encode("utf-8")

        def read(self) -> bytes:
            return self._bytes

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

    google_settings = app_settings_for_tests.model_copy(
        update={
            "google_client_id": "test-client-id.apps.googleusercontent.com",
            "google_client_secret": "test-client-secret",
            "google_redirect_uri": "http://127.0.0.1:8765/api/v1/auth/google/callback",
            "frontend_app_url": "http://127.0.0.1:5173",
        }
    )

    app = create_app(session_factory, app_settings=google_settings)
    with TestClient(app) as client:
        cfg = client.get("/api/v1/auth/google/config")
        assert cfg.status_code == 200
        assert cfg.json()["enabled"] is True

        login_resp = client.get("/api/v1/auth/google/login", follow_redirects=False)
        assert login_resp.status_code == 302
        location = login_resp.headers["location"]
        assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
        state = parse_qs(urlparse(location).query)["state"][0]

        def fake_urlopen(req, timeout=15):
            if "oauth2.googleapis.com/token" in req.full_url:
                return _FakeResp({"access_token": "google-access-123"})
            return _FakeResp(
                {
                    "email": "aarav.mehta@vertextech.in",
                    "email_verified": True,
                    "name": "Aarav Mehta",
                }
            )

        with patch("app.services.auth.urlopen", side_effect=fake_urlopen):
            cb = client.get(
                f"/api/v1/auth/google/callback?code=auth-code-1&state={state}",
                follow_redirects=False,
            )
        assert cb.status_code == 302
        redirected = cb.headers["location"]
        assert redirected.startswith("http://127.0.0.1:5173/#auth_token=")
        token = redirected.split("#auth_token=", 1)[1]

        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "aarav.mehta@vertextech.in"
        assert me.json()["user"]["full_name"] == "Aarav Mehta"
