"""Tests for widget script, direct widget/app ingestion, rate limiting, and deduplication."""

from app.services.feedback_service import save_feedback_item


def _create_product_and_token(client):
    auth = client.post(
        "/api/auth/register",
        json={"name": "Widget Owner", "email": "widget@example.com", "password": "Password123!"},
    ).json()
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    prod = client.post(
        "/api/products",
        headers=headers,
        json={
            "name": "AcmeWeb",
            "description": "SaaS analytics portal.",
            "product_type": "Website",
            "product_url": "https://acme.example.com",
            "keywords": ["acmeweb"],
        },
    ).json()
    return headers, prod["id"], prod["integration_token"]


def test_widget_js_and_direct_ingestion(client):
    widget_js = client.get("/widget.js")
    assert widget_js.status_code == 200
    assert "application/javascript" in widget_js.headers["content-type"]
    assert "/api/ingest/widget" in widget_js.text

    _, product_id, token = _create_product_and_token(client)

    # Missing or invalid token rejected
    assert client.post("/api/ingest/widget", json={"content": "Hello world"}).status_code == 401
    assert (
        client.post(
            "/api/ingest/widget",
            headers={"X-Product-Token": "pm_invalid"},
            json={"content": "Hello world"},
        ).status_code
        == 401
    )

    # Valid widget submission with cross-origin header
    resp = client.post(
        "/api/ingest/widget",
        headers={
            "X-Product-Token": token,
            "Origin": "https://customer-website.example",
        },
        json={
            "content": "Love the clean onboarding flow!",
            "author_name": "Visitor",
            "page_url": "https://customer-website.example/pricing",
        },
    )
    assert resp.status_code == 201
    assert resp.headers.get("access-control-allow-origin") == "*"
    body = resp.json()
    assert body["product_id"] == product_id
    assert body["source"] == "website_widget"
    assert body["duplicate"] is False

    # Mobile & Desktop API submission with idempotent external_id deduplication
    app_payload = {
        "platform": "mobile_api",
        "content": "Crash when uploading large PDF receipts.",
        "external_id": "mobile-evt-99",
    }
    first = client.post("/api/ingest/app", headers={"X-Product-Token": token}, json=app_payload)
    assert first.status_code == 201
    assert first.json()["duplicate"] is False

    second = client.post("/api/ingest/app", headers={"X-Product-Token": token}, json=app_payload)
    assert second.status_code == 201
    assert second.json()["duplicate"] is True
    assert second.json()["id"] == first.json()["id"]


def test_external_platform_deduplication_in_postgres(client, db_session):
    _, product_id, _ = _create_product_and_token(client)

    rec1, is_new1 = save_feedback_item(
        db_session,
        product_id=product_id,
        source="reddit",
        external_id="t3_abc123",
        content="AcmeWeb export CSV is super fast.",
    )
    rec2, is_new2 = save_feedback_item(
        db_session,
        product_id=product_id,
        source="reddit",
        external_id="t3_abc123",
        content="AcmeWeb export CSV is super fast.",
    )
    assert is_new1 is True
    assert is_new2 is False
    assert rec1.id == rec2.id


def test_public_ingest_rate_limiting(client, test_settings):
    test_settings.public_rate_limit_requests = 2
    test_settings.public_rate_limit_window_seconds = 60

    _, _, token = _create_product_and_token(client)

    for i in range(2):
        ok = client.post(
            "/api/ingest/widget",
            headers={"X-Product-Token": token},
            json={"content": f"Feedback item number {i}"},
        )
        assert ok.status_code == 201

    blocked = client.post(
        "/api/ingest/widget",
        headers={"X-Product-Token": token},
        json={"content": "Third request should be rate limited"},
    )
    assert blocked.status_code == 429
    assert "retry-after" in {k.lower() for k in blocked.headers.keys()}

