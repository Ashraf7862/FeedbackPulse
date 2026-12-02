"""Tests for dashboard aggregations and unified feedback filtering + pagination."""

from app.models.feedback_analysis import FeedbackAnalysis
from app.services.feedback_service import save_feedback_item


def test_dashboard_stats_and_feedback_filters(client, db_session):
    reg = client.post(
        "/api/auth/register",
        json={"name": "Dash Owner", "email": "dash@example.com", "password": "Password123!"},
    ).json()
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    p1 = client.post(
        "/api/products",
        headers=headers,
        json={
            "name": "WebSuite",
            "description": "Web CRM.",
            "product_type": "Website",
            "keywords": ["websuite"],
        },
    ).json()
    p2 = client.post(
        "/api/products",
        headers=headers,
        json={
            "name": "iOSWallet",
            "description": "iOS finance app.",
            "product_type": "iOS application",
            "keywords": ["ioswallet"],
        },
    ).json()

    items_spec = [
        (p1["id"], "website_widget", "Really love the new design!", "Positive", "General Feedback"),
        (p1["id"], "reddit", "Crashes when exporting invoices.", "Negative", "Bug Report"),
        (p2["id"], "mobile_api", "Please add FaceID lock.", "Neutral", "Feature Request"),
    ]
    for prod_id, source, content, sentiment, category in items_spec:
        fb, _ = save_feedback_item(
            db_session,
            product_id=prod_id,
            source=source,
            content=content,
        )
        fb.analysis_status = "completed"
        db_session.add(
            FeedbackAnalysis(
                feedback_id=fb.id,
                sentiment=sentiment,
                category=category,
                summary=f"Summary: {content}",
                model_name="gemini-3.6-flash",
            )
        )
    db_session.commit()

    # Dashboard verification
    dash = client.get("/api/dashboard", headers=headers)
    assert dash.status_code == 200
    stats = dash.json()
    assert stats["total_products"] == 2
    assert stats["total_feedback"] == 3
    assert stats["positive_count"] == 1
    assert stats["negative_count"] == 1
    assert stats["neutral_count"] == 1
    assert stats["category_counts"]["Bug Report"] == 1
    assert stats["category_counts"]["Feature Request"] == 1
    assert stats["category_counts"]["General Feedback"] == 1
    assert stats["source_counts"]["reddit"] == 1

    # Filter by product
    f_prod = client.get(f"/api/feedback?product_id={p2['id']}", headers=headers).json()
    assert f_prod["total"] == 1
    assert f_prod["items"][0]["source"] == "mobile_api"

    # Filter by sentiment
    f_sent = client.get("/api/feedback?sentiment=Negative", headers=headers).json()
    assert f_sent["total"] == 1
    assert f_sent["items"][0]["analysis"]["category"] == "Bug Report"

    # Filter by category & pagination
    f_cat = client.get("/api/feedback?category=Feature+Request&page=1&page_size=2", headers=headers).json()
    assert f_cat["total"] == 1
    assert f_cat["items"][0]["analysis"]["category"] == "Feature Request"

