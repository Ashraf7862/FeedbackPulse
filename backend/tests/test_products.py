"""Tests for product CRUD, optional URL, token rotation, and ownership isolation."""


def _register_and_headers(client, name: str, email: str) -> dict:
    resp = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "Password123!"},
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_product_crud_and_optional_url(client):
    headers = _register_and_headers(client, "Owner One", "owner1@example.com")

    # Mobile app without URL succeeds
    create_resp = client.post(
        "/api/products",
        headers=headers,
        json={
            "name": "PocketNotes",
            "description": "Offline-first Android note-taking application.",
            "product_type": "Android application",
            "keywords": "pocketnotes, pocket notes, note sync",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["product_url"] is None
    assert created["keywords"] == ["pocketnotes", "pocket notes", "note sync"]
    assert created["integration_token"].startswith("pm_")
    assert created["integration_token"] in created["widget_snippet"]
    assert created["integration_token"] in created["mobile_api_example"]

    product_id = created["id"]
    old_token = created["integration_token"]

    # Update product
    patch_resp = client.patch(
        f"/api/products/{product_id}",
        headers=headers,
        json={
            "description": "Updated Android & tablet note-taking app.",
            "product_url": "https://play.google.com/store/apps/details?id=com.pocketnotes",
        },
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["product_url"].startswith("https://play.google.com")

    # Rotate token invalidates old token
    rotate_resp = client.post(f"/api/products/{product_id}/rotate-token", headers=headers)
    assert rotate_resp.status_code == 200
    new_token = rotate_resp.json()["integration_token"]
    assert new_token != old_token

    old_ingest = client.post(
        "/api/ingest/app",
        headers={"X-Product-Token": old_token},
        json={"platform": "mobile_api", "content": "Old token should fail."},
    )
    assert old_ingest.status_code == 401

    new_ingest = client.post(
        "/api/ingest/app",
        headers={"X-Product-Token": new_token},
        json={"platform": "mobile_api", "content": "New token works cleanly."},
    )
    assert new_ingest.status_code == 201

    # Delete product cascades cleanly
    del_resp = client.delete(f"/api/products/{product_id}", headers=headers)
    assert del_resp.status_code == 204
    assert client.get(f"/api/products/{product_id}", headers=headers).status_code == 404


def test_product_and_feedback_ownership_isolation(client):
    owner_a = _register_and_headers(client, "Alice", "alice@example.com")
    owner_b = _register_and_headers(client, "Bob", "bob@example.com")

    resp = client.post(
        "/api/products",
        headers=owner_a,
        json={
            "name": "AlicePrivateApp",
            "description": "Private desktop tool.",
            "product_type": "Desktop application",
            "keywords": ["aliceprivate"],
        },
    )
    assert resp.status_code == 201
    product_id = resp.json()["id"]
    token = resp.json()["integration_token"]

    # Submit feedback to Alice's product
    fb_resp = client.post(
        "/api/ingest/app",
        headers={"X-Product-Token": token},
        json={"platform": "desktop_api", "content": "Desktop dark mode looks crisp."},
    )
    assert fb_resp.status_code == 201
    feedback_id = fb_resp.json()["id"]

    # Bob cannot see Alice's product or feedback
    assert client.get("/api/products", headers=owner_b).json() == []
    assert client.get(f"/api/products/{product_id}", headers=owner_b).status_code == 404
    assert client.patch(
        f"/api/products/{product_id}",
        headers=owner_b,
        json={"name": "Hijacked"},
    ).status_code == 404
    assert client.delete(f"/api/products/{product_id}", headers=owner_b).status_code == 404
    assert client.post(f"/api/products/{product_id}/rotate-token", headers=owner_b).status_code == 404
    assert client.post(f"/api/products/{product_id}/summary", headers=owner_b).status_code == 404
    assert client.get("/api/feedback", headers=owner_b).json()["total"] == 0
    assert client.post(f"/api/feedback/{feedback_id}/retry-analysis", headers=owner_b).status_code == 404

