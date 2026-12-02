"""Tests for user registration, login, JWT protection, and logout revocation."""


def test_register_login_and_protected_access(client):
    # Unauthenticated access must fail
    unauth = client.get("/api/auth/me")
    assert unauth.status_code == 401

    # Register user
    reg_resp = client.post(
        "/api/auth/register",
        json={
            "name": "Alice Owner",
            "email": "Alice@Example.com",
            "password": "StrongPassword123",
        },
    )
    assert reg_resp.status_code == 201
    reg_data = reg_resp.json()
    assert reg_data["user"]["email"] == "alice@example.com"
    assert reg_data["token_type"] == "bearer"
    token = reg_data["access_token"]

    # Duplicate email rejected
    dup_resp = client.post(
        "/api/auth/register",
        json={
            "name": "Alice Two",
            "email": "alice@example.com",
            "password": "AnotherPassword123",
        },
    )
    assert dup_resp.status_code == 409

    # Protected /me works with valid JWT
    me_resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["name"] == "Alice Owner"

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    # Valid login issues working JWT
    good_login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword123"},
    )
    assert good_login.status_code == 200
    login_token = good_login.json()["access_token"]

    # Logout revokes JWT server-side
    logout_resp = client.post(
        "/api/auth/logout",
        headers={"Authorization": f"Bearer {login_token}"},
    )
    assert logout_resp.status_code == 200

    # Revoked JWT can no longer access protected endpoints
    revoked_me = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {login_token}"},
    )
    assert revoked_me.status_code == 401

