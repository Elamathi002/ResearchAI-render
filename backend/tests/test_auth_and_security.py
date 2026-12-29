from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.db.models import User
from backend.db.session import SessionLocal
from backend.tests.conftest import register_and_login


def test_register_validation_and_argon2_hashing(client: TestClient) -> None:
    # Mismatched passwords rejected
    bad = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Ada Lovelace",
            "email": "ada@uni.edu",
            "password": "Password123!",
            "confirm_password": "DifferentPassword!",
            "terms_accepted": True,
        },
    )
    assert bad.status_code == 422

    # Valid registration
    data = register_and_login(client, email="ada@uni.edu")
    assert data["access_token"]
    assert data["refresh_token"]
    assert data["user"]["email"] == "ada@uni.edu"
    assert data["dev_verification_token"]

    # Password is Argon2 hashed in DB
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "ada@uni.edu"))
        assert user is not None
        assert user.password_hash.startswith("$argon2")
        assert "StrongPass123!" not in user.password_hash


def test_email_verification_refresh_rotation_and_password_reset(client: TestClient) -> None:
    reg = register_and_login(client, email="scholar@uni.edu")
    access = reg["access_token"]
    refresh_1 = reg["refresh_token"]
    verify_token = reg["dev_verification_token"]

    # Verify email
    v_resp = client.post("/api/v1/auth/verify-email", json={"token": verify_token})
    assert v_resp.status_code == 200
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    assert me.json()["is_verified"] is True

    # Refresh token rotation
    ref_resp = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert ref_resp.status_code == 200
    refresh_2 = ref_resp.json()["refresh_token"]
    assert refresh_2 != refresh_1

    # Old refresh token can no longer be reused
    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert replay.status_code == 401

    # Forgot + reset password
    forgot = client.post("/api/v1/auth/forgot-password", json={"email": "scholar@uni.edu"})
    assert forgot.status_code == 200
    reset_tok = forgot.json()["dev_token"]
    assert reset_tok

    reset = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": reset_tok,
            "new_password": "NewSecurePassword456!",
            "confirm_password": "NewSecurePassword456!",
        },
    )
    assert reset.status_code == 200

    # Refresh_2 must be revoked on password reset
    revoked = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2})
    assert revoked.status_code == 401

    # Login with new password succeeds
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "scholar@uni.edu", "password": "NewSecurePassword456!", "remember_me": True},
    )
    assert login.status_code == 200


def test_login_lockout_and_protected_routes(client: TestClient) -> None:
    register_and_login(client, email="lock@uni.edu")

    for _ in range(5):
        bad = client.post(
            "/api/v1/auth/login",
            json={"email": "lock@uni.edu", "password": "WrongPassword!"},
        )
        assert bad.status_code == 401

    locked = client.post(
        "/api/v1/auth/login",
        json={"email": "lock@uni.edu", "password": "StrongPass123!"},
    )
    assert locked.status_code == 423

    # Protected route requires auth
    assert client.get("/api/v1/dashboard").status_code == 401
    assert client.get("/api/v1/documents").status_code == 401
