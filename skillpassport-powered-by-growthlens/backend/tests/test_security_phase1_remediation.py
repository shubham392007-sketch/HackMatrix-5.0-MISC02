import os
os.environ["APP_ENV"] = "test"

import uuid
import json
import pytest
from datetime import datetime, timezone, timedelta
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB, UUID
from fastapi.testclient import TestClient

# Register SQLite JSONB and UUID compilers before models are instantiated
@compiles(JSONB, "sqlite")
def compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"

@compiles(UUID, "sqlite")
def compile_uuid_sqlite(type_, compiler, **kw):
    return "CHAR(36)"

from backend.app.main import app
from backend.app.models.base import Base
import backend.app.models  # Ensure all models are registered
from backend.app.db.session import get_db
from backend.app.db.reliability import circuit_breaker
from backend.app.core.config import get_settings
from backend.app.api.dependencies import get_current_user, AuthenticatedUser
from backend.app.models.recruiter import EmployerOrganization, OrganizationMembership
from backend.app.models.sharing import (
    ShareLinkRecord,
    ShareAccessEvent,
    UserPassportConfigRecord,
    RecruiterMessage,
)
from backend.app.models.evidence import EvidenceItem
from backend.app.models.user_profile import UserProfile

# Isolated in-memory SQLite engine
engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

with engine.connect() as conn:
    conn.execute(text("ATTACH DATABASE ':memory:' AS auth;"))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS auth.users (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE,
            encrypted_password TEXT,
            email_confirmed_at TEXT,
            created_at TEXT,
            updated_at TEXT,
            raw_user_meta_data TEXT
        );
    """))
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS auth.identities (
            id TEXT PRIMARY KEY,
            provider_id TEXT,
            user_id TEXT,
            identity_data TEXT,
            provider TEXT,
            created_at TEXT,
            updated_at TEXT
        );
    """))
    conn.commit()

# Create all application tables
Base.metadata.create_all(bind=engine)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

circuit_breaker.reset()

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

client = TestClient(app)


# ==============================================================================
# PHASE 1 SECURITY REGRESSION TEST SUITE
# ==============================================================================

class TestSecurityPhase1Remediation:

    @pytest.fixture(autouse=True)
    def setup_method_fixture(self):
        circuit_breaker.reset()
        yield

    # --------------------------------------------------------------------------
    # 1. PASSWORD RESET SECURITY
    # --------------------------------------------------------------------------

    def test_unauthenticated_password_reset_rejected(self):
        """Unauthenticated password reset request must be rejected with 403 Forbidden."""
        res = client.post(
            "/api/v1/auth/reset-password",
            json={"email": "victim@example.com", "new_password": "HackedPassword123!"},
        )
        assert res.status_code == 403
        assert "Direct unauthenticated password resets are disabled" in res.json()["detail"]

    def test_arbitrary_email_and_password_cannot_change_account(self):
        """Verify that an arbitrary email & password cannot update any user in the database."""
        db = TestingSessionLocal()
        user_id = str(uuid.uuid4())
        initial_pw = "OriginalEncryptedPasswordHash"
        db.execute(
            text("INSERT INTO auth.users (id, email, encrypted_password, email_confirmed_at, created_at, updated_at) VALUES (:id, :email, :pw, :confirmed, :now, :now)"),
            {
                "id": user_id,
                "email": "candidate.secure@example.com",
                "pw": initial_pw,
                "confirmed": "2026-01-01T00:00:00Z",
                "now": "2026-01-01T00:00:00Z",
            },
        )
        db.commit()

        # Attacker tries to reset candidate's password
        res = client.post(
            "/api/v1/auth/reset-password",
            json={"email": "candidate.secure@example.com", "new_password": "NewMaliciousPassword999!"},
        )
        assert res.status_code == 403

        # Confirm password in DB was NOT changed
        row = db.execute(
            text("SELECT encrypted_password FROM auth.users WHERE id = :id"),
            {"id": user_id},
        ).fetchone()
        assert row.encrypted_password == initial_pw
        db.close()

    # --------------------------------------------------------------------------
    # 2. PUBLIC SHARING SECURITY
    # --------------------------------------------------------------------------

    def test_valid_share_token_works(self):
        """A valid existing share token resolves to its associated owner and active projection."""
        db = TestingSessionLocal()
        owner_id = uuid.uuid4()
        token = f"sh-valid-{uuid.uuid4().hex[:12]}"

        # Seed profile and share link
        db.add(UserProfile(
            id=owner_id,
            email="candidate.share@example.com",
            display_name="Valid Candidate",
            current_role="Senior Engineer",
        ))
        db.add(ShareLinkRecord(
            owner_user_id=owner_id,
            token=token,
            label="Recruiter Link",
            status="active",
            template_id="classic",
            permissions_json={"sections": {"work_experience": True}},
        ))
        db.commit()
        db.close()

        res = client.get(f"/api/v1/sharing/public/{token}")
        assert res.status_code == 200
        data = res.json()
        assert data.get("shareId") == token or data.get("shareToken") == token
        assert data.get("candidateProfile", {}).get("displayName") == "Valid Candidate"

    def test_random_unknown_token_returns_404_and_no_db_record_created(self):
        """Unknown random token returns 404 and does NOT create any DB records."""
        db = TestingSessionLocal()
        initial_share_count = db.query(ShareLinkRecord).count()
        db.close()

        unknown_token = f"random-unknown-{uuid.uuid4().hex}"
        res = client.get(f"/api/v1/sharing/public/{unknown_token}")
        assert res.status_code == 404
        assert "not found" in res.json()["detail"].lower()

        db = TestingSessionLocal()
        after_count = db.query(ShareLinkRecord).count()
        assert after_count == initial_share_count
        db.close()

    def test_arbitrary_sh_prefix_token_returns_404_no_auto_create(self):
        """Token with 'sh-' prefix must NOT trigger auto-creation or leak recent user config."""
        db = TestingSessionLocal()
        initial_count = db.query(ShareLinkRecord).count()
        db.close()

        res = client.get("/api/v1/sharing/public/sh-arbitrary-hacker-token")
        assert res.status_code == 404
        assert "not found" in res.json()["detail"].lower()

        db = TestingSessionLocal()
        assert db.query(ShareLinkRecord).count() == initial_count
        db.close()

    def test_arbitrary_sp_prefix_token_returns_404_no_auto_create(self):
        """Token with 'sp_' prefix must NOT trigger auto-creation or leak recent user config."""
        db = TestingSessionLocal()
        initial_count = db.query(ShareLinkRecord).count()
        db.close()

        res = client.get("/api/v1/sharing/public/sp_arbitrary_prefix_token")
        assert res.status_code == 404
        assert "not found" in res.json()["detail"].lower()

        db = TestingSessionLocal()
        assert db.query(ShareLinkRecord).count() == initial_count
        db.close()

    def test_expired_token_rejected(self):
        """Expired share link must return 410 Gone."""
        db = TestingSessionLocal()
        owner_id = uuid.uuid4()
        token = f"sh-exp-{uuid.uuid4().hex[:10]}"
        past_time = datetime.now(timezone.utc) - timedelta(days=2)

        db.add(ShareLinkRecord(
            owner_user_id=owner_id,
            token=token,
            label="Expired Link",
            status="active",
            expires_at=past_time,
        ))
        db.commit()
        db.close()

        res = client.get(f"/api/v1/sharing/public/{token}")
        assert res.status_code == 410
        assert "expired" in res.json()["detail"].lower()

    def test_revoked_token_rejected(self):
        """Revoked share link must return 410 Gone."""
        db = TestingSessionLocal()
        owner_id = uuid.uuid4()
        token = f"sh-rev-{uuid.uuid4().hex[:10]}"

        db.add(ShareLinkRecord(
            owner_user_id=owner_id,
            token=token,
            label="Revoked Link",
            status="revoked",
        ))
        db.commit()
        db.close()

        res = client.get(f"/api/v1/sharing/public/{token}")
        assert res.status_code == 410
        assert "revoked" in res.json()["detail"].lower()

    def test_public_pdf_export_follows_identical_permission_rules(self):
        """Public PDF export must follow identical permission rules: 404 for unknown, 410 for revoked/expired."""
        # 1. Unknown token
        res_unknown = client.get(f"/api/v1/sharing/public/unknown-pdf-{uuid.uuid4().hex}/export/pdf")
        assert res_unknown.status_code == 404

        # 2. Arbitrary sh- token
        res_sh = client.get("/api/v1/sharing/public/sh-probe-pdf/export/pdf")
        assert res_sh.status_code == 404

        # 3. Revoked token
        db = TestingSessionLocal()
        owner_id = uuid.uuid4()
        rev_token = f"sh-rev-pdf-{uuid.uuid4().hex[:8]}"
        db.add(ShareLinkRecord(
            owner_user_id=owner_id,
            token=rev_token,
            label="Revoked PDF Link",
            status="revoked",
        ))
        db.commit()
        db.close()

        res_rev = client.get(f"/api/v1/sharing/public/{rev_token}/export/pdf")
        assert res_rev.status_code == 410

    def test_public_evidence_detail_security(self):
        """Evidence detail must not bypass token verification via 'sh-' prefix."""
        db = TestingSessionLocal()
        ev_id = uuid.uuid4()
        owner_id = uuid.uuid4()
        db.add(EvidenceItem(
            id=ev_id,
            owner_user_id=owner_id,
            source_name="repo/pr-101",
            evidence_category="code_contribution",
            title="Private Evidence Artifact",
            description="Detailed evidence description",
            extracted_excerpt="Code snippet excerpt",
            observed_timestamp=datetime.now(timezone.utc),
            contributor_identity="developer@test.io",
            content_hash="a" * 64,
            source_type="github_pull_request",
            source_provider="github",
            is_deleted=False,
        ))
        db.commit()
        db.close()

        # Attacker probes with arbitrary sh- token
        res = client.get(f"/api/v1/sharing/public/sh-fake-token/evidence/{ev_id}")
        assert res.status_code == 404

    def test_send_recruiter_message_security(self):
        """Recruiter message endpoint must return 404 for unknown or preview tokens without existing link."""
        res = client.post(
            "/api/v1/sharing/public/preview-token/messages",
            json={
                "recruiterName": "Probe Recruiter",
                "recruiterEmail": "recruiter@probe.test",
                "organizationName": "Probe Corp",
                "subject": "Inquiry",
                "message": "Hello candidate",
            },
        )
        assert res.status_code == 404

    # --------------------------------------------------------------------------
    # 3. EMAIL VERIFICATION & CANDIDATE REGISTRATION
    # --------------------------------------------------------------------------

    def test_candidate_direct_signup_rejected(self):
        """Candidate direct signup via /api/v1/auth/signup must be rejected with 403 Forbidden."""
        res = client.post(
            "/api/v1/auth/signup",
            json={
                "email": "bypass.candidate@example.com",
                "password": "Password123!",
                "full_name": "Bypass Candidate",
            },
        )
        assert res.status_code == 403
        assert "Direct database registration is disabled" in res.json()["detail"]

    def test_recruiter_registration_does_not_pre_confirm_email(self):
        """Recruiter registration must create the auth.users record with email_confirmed_at = NULL."""
        reg_payload = {
            "work_email": f"hr-{uuid.uuid4().hex[:6]}@techcorp.test",
            "password": "RecruiterPassword123!",
            "full_name": "Hiring Manager",
            "organization_name": f"TechCorp {uuid.uuid4().hex[:4]}",
            "job_title": "Head of Engineering",
        }
        res = client.post("/api/v1/recruiter/auth/register", json=reg_payload)
        assert res.status_code == 201
        user_id = res.json()["user_id"]

        db = TestingSessionLocal()
        row = db.execute(
            text("SELECT email_confirmed_at FROM auth.users WHERE id = :id"),
            {"id": user_id},
        ).fetchone()
        assert row.email_confirmed_at is None
        db.close()

    def test_unverified_recruiter_cannot_access_protected_apis(self):
        """Unverified recruiter token must be rejected with 403 Forbidden."""
        unverified_user = AuthenticatedUser(
            user_id="22222222-2222-2222-2222-222222222222",
            email="unverified.recruiter@test.org",
            role="authenticated",
            metadata={"full_name": "Unverified Recruiter", "role": "recruiter"},
            email_confirmed_at=None,  # Unverified
        )

        app.dependency_overrides[get_current_user] = lambda: unverified_user
        try:
            res = client.get("/api/v1/recruiter/auth/me")
            assert res.status_code == 403
            assert "Email verification required" in res.json()["detail"]
        finally:
            if get_current_user in app.dependency_overrides:
                del app.dependency_overrides[get_current_user]

    def test_verified_recruiter_with_membership_can_access_authorized_apis(self):
        """Verified recruiter with active organization membership can access protected endpoints."""
        user_uuid = uuid.uuid4()
        org_id = uuid.uuid4()
        db = TestingSessionLocal()
        db.add(EmployerOrganization(
            id=org_id,
            name="Authorized Corp",
            slug=f"auth-corp-{uuid.uuid4().hex[:6]}",
            domain="authorizedcorp.test",
        ))
        db.add(OrganizationMembership(
            organization_id=org_id,
            user_id=user_uuid,
            role="recruiter",
            status="active",
            job_title="Talent Lead",
        ))
        db.commit()
        db.close()

        verified_user = AuthenticatedUser(
            user_id=str(user_uuid),
            email="verified.recruiter@authorizedcorp.test",
            role="authenticated",
            metadata={"full_name": "Verified Recruiter", "role": "recruiter"},
            email_confirmed_at="2026-02-01T10:00:00Z",  # Verified
        )

        app.dependency_overrides[get_current_user] = lambda: verified_user
        try:
            res = client.get("/api/v1/recruiter/auth/me")
            assert res.status_code == 200
            data = res.json()
            assert data["email"] == "verified.recruiter@authorizedcorp.test"
            assert data["role"] == "recruiter"
            assert data["organization"]["name"] == "Authorized Corp"
        finally:
            if get_current_user in app.dependency_overrides:
                del app.dependency_overrides[get_current_user]

    def test_retrying_registration_does_not_create_duplicate_org_or_membership(self):
        """Retrying registration with an already registered email must return 409 Conflict without duplicating records."""
        unique_email = f"lead-{uuid.uuid4().hex[:6]}@innovate.test"
        org_name = f"InnovateOrg-{uuid.uuid4().hex[:4]}"
        reg_payload = {
            "work_email": unique_email,
            "password": "ValidPassword123!",
            "full_name": "Lead Recruiter",
            "organization_name": org_name,
            "job_title": "Recruiting Director",
        }

        # 1. First registration succeeds
        res1 = client.post("/api/v1/recruiter/auth/register", json=reg_payload)
        assert res1.status_code == 201

        db = TestingSessionLocal()
        org_count_1 = db.query(EmployerOrganization).filter(EmployerOrganization.name == org_name).count()
        mem_count_1 = db.query(OrganizationMembership).count()
        assert org_count_1 == 1
        db.close()

        # 2. Retry registration with same email
        res2 = client.post("/api/v1/recruiter/auth/register", json=reg_payload)
        assert res2.status_code == 409
        assert "already exists" in res2.json()["detail"].lower()

        # 3. Confirm counts did not increase
        db = TestingSessionLocal()
        org_count_2 = db.query(EmployerOrganization).filter(EmployerOrganization.name == org_name).count()
        mem_count_2 = db.query(OrganizationMembership).count()
        assert org_count_2 == org_count_1
        assert mem_count_2 == mem_count_1
        db.close()

    # --------------------------------------------------------------------------
    # 4. RECRUITER ACCESS & TENANT ISOLATION
    # --------------------------------------------------------------------------

    def test_unauthenticated_recruiter_access_denied(self):
        """Unauthenticated or invalid token request to recruiter protected endpoint must return 401 Unauthorized."""
        # Test with invalid bearer token format/signature
        res = client.get("/api/v1/recruiter/auth/me", headers={"Authorization": "Bearer invalid.token.payload"})
        assert res.status_code == 401

        # Test with malformed header
        res_malformed = client.get("/api/v1/recruiter/auth/me", headers={"Authorization": "NotBearer xyz"})
        assert res_malformed.status_code == 401

    def test_candidate_account_cannot_access_recruiter_endpoints(self):
        """Candidate account without manager/recruiter role or membership is denied access with 403 Forbidden."""
        candidate_uuid = uuid.uuid4()
        candidate_user = AuthenticatedUser(
            user_id=str(candidate_uuid),
            email="candidate.pure@talent.test",
            role="authenticated",
            metadata={"full_name": "Pure Candidate", "role": "employee"},
            email_confirmed_at="2026-01-01T00:00:00Z",
        )

        app.dependency_overrides[get_current_user] = lambda: candidate_user
        try:
            res = client.get("/api/v1/recruiter/auth/me")
            assert res.status_code == 403
            assert "does not have an active manager or employer membership" in res.json()["detail"]
        finally:
            if get_current_user in app.dependency_overrides:
                del app.dependency_overrides[get_current_user]
