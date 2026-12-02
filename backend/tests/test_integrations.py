"""Tests for external platform integration status, error handling, and collection logs."""

import asyncio

import httpx

from app.integrations.facebook import FacebookIntegration
from app.integrations.instagram import InstagramIntegration
from app.integrations.reddit import RedditIntegration
from app.integrations.youtube import YouTubeIntegration
from app.models.product import Product
from app.models.user import User
from app.services.collection_service import collect_external_feedback_for_product
from app.utils.security import (
    encrypt_integration_token,
    hash_integration_token,
    hash_password,
)
from tests.conftest import TestingSessionLocal, make_test_settings


def test_monitoring_reports_unconfigured_integrations_honestly(client):
    reg = client.post(
        "/api/auth/register",
        json={"name": "Mon Owner", "email": "mon@example.com", "password": "Password123!"},
    ).json()
    headers = {"Authorization": f"Bearer {reg['access_token']}"}

    mon = client.get("/api/monitoring", headers=headers)
    assert mon.status_code == 200
    data = mon.json()
    platforms = {p["platform_name"]: p for p in data["platforms"]}
    assert set(platforms.keys()) == {"reddit", "youtube", "instagram", "facebook"}
    for name, info in platforms.items():
        assert info["status"] == "unconfigured", name
        assert info["status_detail"]

    # Manual collection trigger on product returns honest per-platform status without failing
    prod = client.post(
        "/api/products",
        headers=headers,
        json={
            "name": "MonitorApp",
            "description": "App under monitoring.",
            "product_type": "Website",
            "keywords": ["monitorapp"],
        },
    ).json()
    collect_resp = client.post(f"/api/products/{prod['id']}/collect", headers=headers)
    assert collect_resp.status_code == 200
    outcomes = {o["platform_name"]: o for o in collect_resp.json()["outcomes"]}
    assert set(outcomes.keys()) == {"reddit", "youtube", "instagram", "facebook"}
    assert all(o["status"] == "unconfigured" for o in outcomes.values())

    # Healthcheck and frontend entry page work even with all external platforms unconfigured
    assert client.get("/health").status_code == 200
    assert client.get("/").status_code == 200


def test_external_integrations_collection_dedup_and_error_handling(db_session):
    asyncio.run(_run_external_integrations_test(db_session))


async def _run_external_integrations_test(db_session):
    user = User(name="Ext Owner", email="ext@example.com", hashed_password=hash_password("Password123!"))
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token = "pm_ext_test_token"
    product = Product(
        owner_id=user.id,
        name="StreamDeck",
        description="Creator studio companion.",
        product_type="Desktop application",
        keywords=["streamdeck"],
        integration_token_hash=hash_integration_token(token),
        integration_token_encrypted=encrypt_integration_token(token, "secret"),
        integration_token_prefix="pm_ext_te...",
    )
    db_session.add(product)
    db_session.commit()
    db_session.refresh(product)

    settings = make_test_settings(
        reddit_client_id="rid",
        reddit_client_secret="rsec",
        youtube_api_key="ytkey",
        instagram_access_token="igtok",
        instagram_business_account_id="17841400001",
        facebook_page_access_token="fbtok",
        facebook_page_id="9990001",
    )

    def reddit_handler(req: httpx.Request) -> httpx.Response:
        if "/api/v1/access_token" in str(req.url):
            return httpx.Response(200, json={"access_token": "reddit-bearer"})
        return httpx.Response(
            200,
            json={
                "data": {
                    "children": [
                        {
                            "data": {
                                "name": "t3_r1",
                                "title": "StreamDeck plugin works great",
                                "selftext": "Zero lag on macOS.",
                                "permalink": "/r/macapps/comments/r1/streamdeck/",
                                "author": "dev_jane",
                                "created_utc": 1730000000,
                            }
                        }
                    ]
                }
            },
        )

    def youtube_handler(req: httpx.Request) -> httpx.Response:
        if "/search" in str(req.url):
            return httpx.Response(200, json={"items": [{"id": {"videoId": "vid12345678"}}]})
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": "yt_c1",
                        "snippet": {
                            "topLevelComment": {
                                "snippet": {
                                    "textDisplay": "StreamDeck hotkeys stopped saving after update.",
                                    "authorDisplayName": "CreatorBob",
                                    "publishedAt": "2026-11-20T10:00:00Z",
                                }
                            }
                        },
                    }
                ]
            },
        )

    # Instagram simulates valid API token restriction error (code 190)
    def instagram_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={"error": {"code": 190, "message": "Invalid OAuth access token."}},
        )

    # Facebook simulates rate limit error (code 4)
    def facebook_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={"error": {"code": 4, "message": "Application request limit reached."}},
        )

    adapters = [
        RedditIntegration(settings, transport=httpx.MockTransport(reddit_handler)),
        YouTubeIntegration(settings, transport=httpx.MockTransport(youtube_handler)),
        InstagramIntegration(settings, transport=httpx.MockTransport(instagram_handler)),
        FacebookIntegration(settings, transport=httpx.MockTransport(facebook_handler)),
    ]

    outcomes_run1 = await collect_external_feedback_for_product(
        TestingSessionLocal,
        product.id,
        settings,
        integrations=adapters,
        run_analysis=False,
    )
    by_name1 = {o.platform_name: o for o in outcomes_run1}
    assert by_name1["reddit"].status == "success"
    assert by_name1["reddit"].collected_count == 1
    assert by_name1["youtube"].status == "success"
    assert by_name1["youtube"].collected_count == 1
    assert by_name1["instagram"].status == "restricted"
    assert by_name1["facebook"].status == "rate_limited"

    # Running again skips duplicates via external_id!
    outcomes_run2 = await collect_external_feedback_for_product(
        TestingSessionLocal,
        product.id,
        settings,
        integrations=adapters,
        run_analysis=False,
    )
    by_name2 = {o.platform_name: o for o in outcomes_run2}
    assert by_name2["reddit"].collected_count == 0
    assert by_name2["reddit"].skipped_duplicates == 1
    assert by_name2["youtube"].collected_count == 0
    assert by_name2["youtube"].skipped_duplicates == 1
