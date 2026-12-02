from collections.abc import Generator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.api.dependencies import require_company_member, require_company_reviewer
from app.models.auth import CompanyMembership, User
from app.models.company import Company
from app.db.base import Base
from app.db.session import create_database_engine
from app.main import create_app


def authenticate_test_client(test_client: TestClient) -> None:
    requested = test_client.post(
        "/api/v1/auth/request-otp", json={"email": "tester@clausewise.local", "full_name": "Test Admin"}
    )
    assert requested.status_code == 200, requested.text
    code = requested.json().get("dev_otp_code")
    assert code, "Tests require the local OTP delivery mode."
    verified = test_client.post(
        "/api/v1/auth/verify-otp",
        json={"email": "tester@clausewise.local", "code": code, "full_name": "Test Admin"},
    )
    assert verified.status_code == 200, verified.text
    test_client.headers.update({"Authorization": f"Bearer {verified.json()['access_token']}"})
    # Explicitly attach pre-auth fixture companies to this test identity. This
    # replaces the removed production-time automatic legacy-company claim.
    with test_client.app.state.session_factory() as session:
        user = session.get(User, UUID(verified.json()["user"]["id"]))
        assert user is not None
        owned_ids = {row[0] for row in session.query(CompanyMembership.company_id).distinct().all()}
        for company in session.query(Company).all():
            if company.id not in owned_ids:
                session.add(CompanyMembership(user_id=user.id, company_id=company.id, role="admin"))
        session.commit()


@pytest.fixture
def session_factory(tmp_path) -> Generator[sessionmaker[Session], None, None]:
    database_path = tmp_path / "test.db"
    engine = create_database_engine(f"sqlite:///{database_path}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)
    yield factory
    engine.dispose()


@pytest.fixture
def app_settings_for_tests(tmp_path):
    return settings.model_copy(
        update={
            "tender_llm_provider": "rule_based",
            "tender_document_storage_dir": tmp_path / "tender-documents",
            "company_document_storage_dir": tmp_path / "company-documents",
            "workflow_checkpoint_db_path": tmp_path / "workflow-checkpoints.sqlite",
            "auth_expose_dev_otp": True,
        }
    )


@pytest.fixture
def unauthenticated_client(
    session_factory: sessionmaker[Session],
    app_settings_for_tests,
) -> Generator[TestClient, None, None]:
    app = create_app(
        session_factory,
        app_settings=app_settings_for_tests,
    )
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client(
    session_factory: sessionmaker[Session],
    app_settings_for_tests,
) -> Generator[TestClient, None, None]:
    app = create_app(
        session_factory,
        app_settings=app_settings_for_tests,
    )
    with TestClient(app) as test_client:
        authenticate_test_client(test_client)
        # Tests often seed legacy company rows directly. Model the explicit test-user
        # assignment here; production requests never receive this fixture behavior.
        from fastapi import Depends
        from app.api.dependencies import get_app_settings, get_current_user, get_session

        def test_company_membership(
            company_id: UUID,
            user: User = Depends(get_current_user),
            session: Session = Depends(get_session),
            app_settings=Depends(get_app_settings),
        ):
            membership = session.query(CompanyMembership).filter_by(
                user_id=user.id, company_id=company_id
            ).first()
            if membership is None and session.get(Company, company_id) is not None:
                membership = CompanyMembership(user_id=user.id, company_id=company_id, role="admin")
                session.add(membership)
                session.commit()
            if membership is None:
                from app.core.errors import ApplicationError
                raise ApplicationError(404, "company_not_found", "Not found", "Company not found.")
            return membership

        app.dependency_overrides[require_company_member] = test_company_membership
        app.dependency_overrides[require_company_reviewer] = lambda: None
        yield test_client
