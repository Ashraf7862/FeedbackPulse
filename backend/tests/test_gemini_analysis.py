"""Tests for Gemini AI service structured output, failure handling, retries, and summaries."""

import asyncio
import json
import logging

import httpx
import pytest
from sqlalchemy import func, select

from app.ai.gemini_service import (
    GeminiInvalidResponseError,
    GeminiService,
    GeminiServiceError,
    GeminiTimeoutError,
)
from app.ai.ollama_service import OllamaService
from app.config import Settings
from app.models.feedback import Feedback
from app.models.feedback_analysis import FeedbackAnalysis
from app.models.product import Product
from app.models.user import User
from app.services.analysis_service import (
    analyze_feedback_by_id,
    generate_product_summary,
)
from app.services.feedback_service import save_feedback_item
from app.utils.security import (
    encrypt_integration_token,
    hash_integration_token,
    hash_password,
)
from tests.conftest import TestingSessionLocal, make_test_settings


def _seed_product(db_session):
    user = User(name="AI Tester", email="ai@example.com", hashed_password=hash_password("Password123!"))
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token = "pm_test_ai_token_123456"
    product = Product(
        owner_id=user.id,
        name="PulseApp",
        description="Task and release analytics tool.",
        product_type="Website",
        keywords=["pulseapp"],
        integration_token_hash=hash_integration_token(token),
        integration_token_encrypted=encrypt_integration_token(token, "secret"),
        integration_token_prefix="pm_test_ai...",
    )
    db_session.add(product)
    db_session.commit()
    db_session.refresh(product)
    return product


def test_gemini_analysis_success_and_idempotency(db_session):
    asyncio.run(_run_gemini_analysis_success_and_idempotency(db_session))


async def _run_gemini_analysis_success_and_idempotency(db_session):
    product = _seed_product(db_session)
    fb, _ = save_feedback_item(
        db_session,
        product_id=product.id,
        source="website_widget",
        content="Please add dark mode to the settings screen.",
    )

    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        assert request.headers["x-goog-api-key"] == "fake-key-for-transport-test"
        body = json.loads(request.content.decode("utf-8"))
        assert "fake-key-for-transport-test" not in json.dumps(body)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "sentiment": "Neutral",
                                            "category": "Feature Request",
                                            "summary": "User requests dark mode in settings.",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    settings = make_test_settings(gemini_api_key="fake-key-for-transport-test")
    gemini = GeminiService(settings, transport=httpx.MockTransport(handler))

    analyzed = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini)
    assert analyzed.analysis_status == "completed"
    assert analyzed.analysis.sentiment == "Neutral"
    assert analyzed.analysis.category == "Feature Request"
    assert analyzed.analysis.summary == "User requests dark mode in settings."
    assert call_count == 1

    # Calling again does not re-call Gemini unnecessarily
    rechecked = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini)
    assert rechecked.analysis_status == "completed"
    assert call_count == 1


def test_gemini_failure_states_and_retry(db_session, monkeypatch):
    asyncio.run(_run_gemini_failure_states_and_retry(db_session, monkeypatch))


async def _run_gemini_failure_states_and_retry(db_session, monkeypatch):
    async def fast_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("app.ai.gemini_service.asyncio.sleep", fast_sleep)

    product = _seed_product(db_session)
    fb, _ = save_feedback_item(
        db_session,
        product_id=product.id,
        source="mobile_api",
        content="App crashes when exporting CSV.",
    )

    # 1. Missing API key preserves feedback and marks failed cleanly
    unconfigured_gemini = GeminiService(make_test_settings(gemini_api_key=None))
    res1 = await analyze_feedback_by_id(TestingSessionLocal, fb.id, unconfigured_gemini)
    assert res1.analysis_status == "failed"
    assert "not configured" in res1.analysis_error.lower()
    assert res1.content == "App crashes when exporting CSV."

    # 2. HTTP 429 quota exceeded handled gracefully
    quota_gemini = GeminiService(
        make_test_settings(gemini_api_key="test-key"),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(429, json={"error": {"message": "Quota exceeded"}})
        ),
    )
    res2 = await analyze_feedback_by_id(TestingSessionLocal, fb.id, quota_gemini)
    assert res2.analysis_status == "failed"
    assert "quota" in res2.analysis_error.lower()

    # 3. Malformed JSON / invalid schema handled gracefully
    bad_json_gemini = GeminiService(
        make_test_settings(gemini_api_key="test-key"),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "{bad-json"}]}}]},
            )
        ),
    )
    res3 = await analyze_feedback_by_id(TestingSessionLocal, fb.id, bad_json_gemini)
    assert res3.analysis_status == "failed"
    assert "malformed" in res3.analysis_error.lower()

    # 4. Retry succeeds when Gemini returns valid structured response
    good_gemini = GeminiService(
        make_test_settings(gemini_api_key="test-key"),
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "sentiment": "Negative",
                                                "category": "Bug Report",
                                                "summary": "App crashes during CSV export.",
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
        ),
    )
    res4 = await analyze_feedback_by_id(TestingSessionLocal, fb.id, good_gemini)
    assert res4.analysis_status == "completed"
    assert res4.analysis.sentiment == "Negative"
    assert res4.analysis.category == "Bug Report"


def test_product_summary_insufficient_data_and_success(db_session):
    asyncio.run(_run_product_summary_insufficient_data_and_success(db_session))


async def _run_product_summary_insufficient_data_and_success(db_session):
    product = _seed_product(db_session)

    # Fewer than 3 analyzed items -> explicit insufficient_data without calling Gemini
    fb1, _ = save_feedback_item(
        db_session, product_id=product.id, source="website_widget", content="Love the clean dashboard."
    )
    fb2, _ = save_feedback_item(
        db_session, product_id=product.id, source="website_widget", content="Export button is slow."
    )
    fb3, _ = save_feedback_item(
        db_session, product_id=product.id, source="mobile_api", content="Please add SSO login."
    )

    per_item_responses = iter(
        [
            {"sentiment": "Positive", "category": "General Feedback", "summary": "Likes clean dashboard."},
            {"sentiment": "Negative", "category": "Bug Report", "summary": "Slow export button."},
            {"sentiment": "Neutral", "category": "Feature Request", "summary": "Requests SSO login."},
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        prompt_text = body["contents"][0]["parts"][0]["text"]
        if "product intelligence brief" in prompt_text.lower():
            payload = {
                "overall_sentiment": "Neutral",
                "summary_text": "Customers appreciate the clean dashboard while reporting slow exports and requesting SSO.",
                "common_complaints": ["Slow export button"],
                "requested_features": ["SSO login"],
                "repeated_issues": [],
                "positive_highlights": ["Clean dashboard"],
                "important_trends": ["Mixed feedback across export speed and authentication options."],
            }
        else:
            payload = next(per_item_responses)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    gemini = GeminiService(
        make_test_settings(gemini_api_key="test-key"),
        transport=httpx.MockTransport(handler),
    )

    # Before 3 analyzed items, summary reports insufficient_data
    await analyze_feedback_by_id(TestingSessionLocal, fb1.id, gemini)
    insufficient = await generate_product_summary(TestingSessionLocal, product.id, gemini)
    assert insufficient.status == "insufficient_data"
    assert "insufficient" in insufficient.summary_text.lower()

    # Once >= 3 items are analyzed, summary generates and stores structured findings
    await analyze_feedback_by_id(TestingSessionLocal, fb2.id, gemini)
    await analyze_feedback_by_id(TestingSessionLocal, fb3.id, gemini)
    completed = await generate_product_summary(TestingSessionLocal, product.id, gemini)
    assert completed.status == "completed"
    assert completed.overall_sentiment == "Neutral"
    assert completed.feedback_count_snapshot == 3
    assert completed.requested_features == ["SSO login"]


def test_retry_analysis_endpoint_preserves_feedback_on_failure(client):
    reg = client.post(
        "/api/auth/register",
        json={"name": "Retry Owner", "email": "retry@example.com", "password": "Password123!"},
    ).json()
    headers = {"Authorization": f"Bearer {reg['access_token']}"}
    prod = client.post(
        "/api/products",
        headers=headers,
        json={
            "name": "RetryApp",
            "description": "Desktop app.",
            "product_type": "Desktop application",
            "keywords": ["retryapp"],
        },
    ).json()

    ingest = client.post(
        "/api/ingest/app",
        headers={"X-Product-Token": prod["integration_token"]},
        json={"platform": "desktop_api", "content": "Window resizing feels sluggish."},
    )
    assert ingest.status_code == 201
    feedback_id = ingest.json()["id"]

    retry_resp = client.post(f"/api/feedback/{feedback_id}/retry-analysis", headers=headers)
    assert retry_resp.status_code == 200
    body = retry_resp.json()
    assert body["content"] == "Window resizing feels sluggish."
    assert body["analysis_status"] == "failed"
    assert "not configured" in body["analysis_error"].lower()


def _valid_gemini_response_payload(
    sentiment: str = "Positive",
    category: str = "General Feedback",
    summary: str = "Customer praised the responsive UI.",
) -> dict:
    return {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "sentiment": sentiment,
                                    "category": category,
                                    "summary": summary,
                                }
                            )
                        }
                    ]
                }
            }
        ]
    }


def test_gemini_retry_503_then_success_prevents_duplicates(db_session, monkeypatch, caplog):
    asyncio.run(_run_gemini_retry_503_then_success(db_session, monkeypatch, caplog))


async def _run_gemini_retry_503_then_success(db_session, monkeypatch, caplog):
    recorded_delays = []

    async def fake_sleep(delay: float) -> None:
        recorded_delays.append(delay)

    monkeypatch.setattr("app.ai.gemini_service.asyncio.sleep", fake_sleep)

    product = _seed_product(db_session)
    fb, _ = save_feedback_item(
        db_session,
        product_id=product.id,
        source="website_widget",
        content="Dashboard loads very fast after the update.",
    )

    attempts = 0
    secret_key = "fake-secret-key-never-log"

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, json={"error": {"message": "Service temporarily unavailable"}})
        return httpx.Response(200, json=_valid_gemini_response_payload())

    settings = make_test_settings(gemini_api_key=secret_key, gemini_timeout_seconds=17.5)
    gemini = GeminiService(settings, transport=httpx.MockTransport(handler))

    with caplog.at_level(logging.WARNING, logger="app.ai.gemini_service"):
        result = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini)

    assert attempts == 2
    assert len(recorded_delays) == 1
    assert 1.7 <= recorded_delays[0] <= 2.3
    assert result.analysis_status == "completed"
    assert result.analysis.sentiment == "Positive"

    # Verify retry logging contains status, model, attempt number, and no secrets
    assert any("status=503" in rec.message and "attempt=1/4" in rec.message and settings.gemini_model in rec.message for rec in caplog.records)
    assert all(secret_key not in rec.message for rec in caplog.records)

    # Verify zero duplicate feedback or analysis rows in PostgreSQL
    assert db_session.scalar(select(func.count(Feedback.id))) == 1
    assert db_session.scalar(select(func.count(FeedbackAnalysis.id))) == 1


def test_gemini_retry_timeout_then_success(db_session, monkeypatch, caplog):
    asyncio.run(_run_gemini_retry_timeout_then_success(db_session, monkeypatch, caplog))


async def _run_gemini_retry_timeout_then_success(db_session, monkeypatch, caplog):
    recorded_delays = []

    async def fake_sleep(delay: float) -> None:
        recorded_delays.append(delay)

    monkeypatch.setattr("app.ai.gemini_service.asyncio.sleep", fake_sleep)

    product = _seed_product(db_session)
    fb, _ = save_feedback_item(
        db_session,
        product_id=product.id,
        source="mobile_api",
        content="Push notifications arrive reliably now.",
    )

    attempts = 0
    seen_timeouts = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        seen_timeouts.append(request.extensions.get("timeout"))
        if attempts == 1:
            raise httpx.ReadTimeout("Simulated read timeout", request=request)
        return httpx.Response(200, json=_valid_gemini_response_payload())

    settings = make_test_settings(gemini_api_key="test-key", gemini_timeout_seconds=19.0)
    gemini = GeminiService(settings, transport=httpx.MockTransport(handler))

    with caplog.at_level(logging.WARNING, logger="app.ai.gemini_service"):
        result = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini)

    assert attempts == 2
    assert len(recorded_delays) == 1
    assert all(t["read"] == 19.0 for t in seen_timeouts if t)
    assert result.analysis_status == "completed"
    assert any("exception=ReadTimeout" in rec.message and "attempt=1/4" in rec.message and settings.gemini_model in rec.message for rec in caplog.records)
    assert db_session.scalar(select(func.count(Feedback.id))) == 1
    assert db_session.scalar(select(func.count(FeedbackAnalysis.id))) == 1


def test_gemini_retry_exhausted_all_attempts(db_session, monkeypatch):
    asyncio.run(_run_gemini_retry_exhausted_all_attempts(db_session, monkeypatch))


async def _run_gemini_retry_exhausted_all_attempts(db_session, monkeypatch):
    recorded_delays = []

    async def fake_sleep(delay: float) -> None:
        recorded_delays.append(delay)

    monkeypatch.setattr("app.ai.gemini_service.asyncio.sleep", fake_sleep)

    product = _seed_product(db_session)
    fb, _ = save_feedback_item(
        db_session,
        product_id=product.id,
        source="desktop_api",
        content="App failed to sync workspace settings.",
    )

    attempts_503 = 0

    def handler_503(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts_503
        attempts_503 += 1
        return httpx.Response(503, json={"error": {"message": "Overloaded"}})

    gemini_503 = GeminiService(
        make_test_settings(gemini_api_key="test-key"),
        transport=httpx.MockTransport(handler_503),
    )
    failed = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini_503)

    assert attempts_503 == 4  # 1 initial + 3 retries
    assert len(recorded_delays) == 3
    assert 1.7 <= recorded_delays[0] <= 2.3
    assert 3.4 <= recorded_delays[1] <= 4.6
    assert 6.8 <= recorded_delays[2] <= 9.2
    assert all(d <= 10.0 for d in recorded_delays)
    assert failed.analysis_status == "failed"
    assert "server error (503)" in failed.analysis_error.lower()
    assert db_session.scalar(select(func.count(FeedbackAnalysis.id))) == 0

    # Also verify timeout exhaustion raises GeminiTimeoutError cleanly after 4 attempts
    recorded_delays.clear()
    timeout_attempts = 0

    def handler_timeout(request: httpx.Request) -> httpx.Response:
        nonlocal timeout_attempts
        timeout_attempts += 1
        raise httpx.ReadTimeout("Persistent timeout", request=request)

    gemini_timeout = GeminiService(
        make_test_settings(gemini_api_key="test-key"),
        transport=httpx.MockTransport(handler_timeout),
    )
    with pytest.raises(GeminiTimeoutError, match="timed out"):
        await gemini_timeout.analyze_feedback(
            product_name="PulseApp",
            product_type="Website",
            source="desktop_api",
            content="Test timeout exhaustion",
        )
    assert timeout_attempts == 4
    assert len(recorded_delays) == 3


def test_gemini_non_retryable_errors_not_retried(monkeypatch):
    asyncio.run(_run_gemini_non_retryable_errors_not_retried(monkeypatch))


async def _run_gemini_non_retryable_errors_not_retried(monkeypatch):
    recorded_delays = []

    async def fake_sleep(delay: float) -> None:
        recorded_delays.append(delay)

    monkeypatch.setattr("app.ai.gemini_service.asyncio.sleep", fake_sleep)

    for status_code in (400, 401, 403, 404):
        attempts = 0

        def handler(_request: httpx.Request, code: int = status_code) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            return httpx.Response(code, json={"error": {"message": f"Error {code}"}})

        gemini = GeminiService(
            make_test_settings(gemini_api_key="bad-key"),
            transport=httpx.MockTransport(handler),
        )
        with pytest.raises(GeminiServiceError) as exc_info:
            await gemini.analyze_feedback(
                product_name="PulseApp",
                product_type="Website",
                source="website_widget",
                content="Should not retry non-transient errors.",
            )

        assert attempts == 1, f"HTTP {status_code} must not be retried"
        assert recorded_delays == []
        assert exc_info.value.is_retryable is False

    # Invalid JSON / schema error must not be retried
    invalid_attempts = 0

    def invalid_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal invalid_attempts
        invalid_attempts += 1
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps({"sentiment": "Unknown"})}]}}]},
        )

    gemini_invalid = GeminiService(
        make_test_settings(gemini_api_key="test-key"),
        transport=httpx.MockTransport(invalid_handler),
    )
    with pytest.raises(GeminiInvalidResponseError):
        await gemini_invalid.analyze_feedback(
            product_name="PulseApp",
            product_type="Website",
            source="website_widget",
            content="Invalid schema must not retry.",
        )
    assert invalid_attempts == 1
    assert recorded_delays == []


def test_gemini_additional_transient_codes_and_network_error_retry(monkeypatch):
    asyncio.run(_run_additional_transient_retry(monkeypatch))


async def _run_additional_transient_retry(monkeypatch):
    recorded_delays = []

    async def fake_sleep(delay: float) -> None:
        recorded_delays.append(delay)

    monkeypatch.setattr("app.ai.gemini_service.asyncio.sleep", fake_sleep)

    for transient_code in (408, 429, 500, 502, 503, 504):
        attempts = 0

        def handler(_request: httpx.Request, code: int = transient_code) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return httpx.Response(code, json={"error": {"message": f"Transient {code}"}})
            return httpx.Response(200, json=_valid_gemini_response_payload())

        gemini = GeminiService(
            make_test_settings(gemini_api_key="test-key"),
            transport=httpx.MockTransport(handler),
        )
        out = await gemini.analyze_feedback(
            product_name="PulseApp",
            product_type="Website",
            source="website_widget",
            content="Works great after transient retry.",
        )
        assert attempts == 2, f"Expected retry for HTTP {transient_code}"
        assert out.sentiment == "Positive"

    # Temporary HTTPX network error (ConnectError) retries and succeeds
    net_attempts = 0

    def net_handler(request: httpx.Request) -> httpx.Response:
        nonlocal net_attempts
        net_attempts += 1
        if net_attempts == 1:
            raise httpx.ConnectError("Temporary connection failure", request=request)
        return httpx.Response(200, json=_valid_gemini_response_payload())

    gemini_net = GeminiService(
        make_test_settings(gemini_api_key="test-key"),
        transport=httpx.MockTransport(net_handler),
    )
    net_out = await gemini_net.analyze_feedback(
        product_name="PulseApp",
        product_type="Website",
        source="website_widget",
        content="Recovered after ConnectError.",
    )
    assert net_attempts == 2
    assert net_out.sentiment == "Positive"


def _valid_ollama_response_payload(
    sentiment: str = "Negative",
    category: str = "Bug Report",
    summary: str = "Export fails when workspace has large files.",
) -> dict:
    return {
        "model": "qwen2.5:1.5b",
        "message": {
            "role": "assistant",
            "content": json.dumps(
                {
                    "sentiment": sentiment,
                    "category": category,
                    "summary": summary,
                }
            ),
        },
        "done": True,
    }


def test_ollama_settings_defaults(monkeypatch):
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_TIMEOUT_SECONDS", raising=False)

    cfg = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://postgres@localhost:5432/product_manager_test",
        jwt_secret_key="a" * 40,
    )
    assert cfg.ollama_base_url == "http://localhost:11434"
    assert cfg.ollama_model == "qwen2.5:1.5b"
    assert cfg.ollama_timeout_seconds == 60.0


def test_gemini_succeeds_ollama_not_called(db_session):
    asyncio.run(_run_gemini_succeeds_ollama_not_called(db_session))


async def _run_gemini_succeeds_ollama_not_called(db_session):
    product = _seed_product(db_session)
    fb, _ = save_feedback_item(
        db_session,
        product_id=product.id,
        source="website_widget",
        content="Great onboarding experience!",
    )

    ollama_calls = 0

    def ollama_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal ollama_calls
        ollama_calls += 1
        raise AssertionError("Ollama fallback should not be called when Gemini succeeds.")

    gemini = GeminiService(
        make_test_settings(gemini_api_key="test-key"),
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json=_valid_gemini_response_payload())
        ),
    )
    ollama = OllamaService(
        make_test_settings(ollama_base_url="http://localhost:11434"),
        transport=httpx.MockTransport(ollama_handler),
    )

    result = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini, ollama=ollama)
    assert result.analysis_status == "completed"
    assert result.analysis.model_name == "gemini-3.6-flash"
    assert ollama_calls == 0


def test_gemini_503_falls_back_to_ollama_and_no_duplicates(db_session, monkeypatch):
    asyncio.run(_run_gemini_503_falls_back_to_ollama(db_session, monkeypatch))


async def _run_gemini_503_falls_back_to_ollama(db_session, monkeypatch):
    async def fast_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("app.ai.gemini_service.asyncio.sleep", fast_sleep)

    product = _seed_product(db_session)
    fb, _ = save_feedback_item(
        db_session,
        product_id=product.id,
        source="mobile_api",
        content="Export fails whenever my project includes large attachments.",
    )

    gemini_calls = 0
    ollama_calls = 0
    ollama_payloads = []

    def gemini_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal gemini_calls
        gemini_calls += 1
        return httpx.Response(503, json={"error": {"message": "Model overloaded"}})

    def ollama_handler(request: httpx.Request) -> httpx.Response:
        nonlocal ollama_calls
        ollama_calls += 1
        assert str(request.url) == "http://localhost:11434/api/chat"
        body = json.loads(request.content.decode("utf-8"))
        ollama_payloads.append(body)
        return httpx.Response(200, json=_valid_ollama_response_payload())

    settings = make_test_settings(
        gemini_api_key="test-key",
        ollama_base_url="http://localhost:11434",
        ollama_model="qwen2.5:1.5b",
        ollama_timeout_seconds=60.0,
    )
    gemini = GeminiService(settings, transport=httpx.MockTransport(gemini_handler))
    ollama = OllamaService(settings, transport=httpx.MockTransport(ollama_handler))

    result = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini, ollama=ollama)
    assert gemini_calls == 4
    assert ollama_calls == 1
    assert ollama_payloads[0]["model"] == "qwen2.5:1.5b"
    assert ollama_payloads[0]["stream"] is False
    assert set(ollama_payloads[0]["format"]["properties"].keys()) == {"sentiment", "category", "summary"}
    assert result.analysis_status == "completed"
    assert result.analysis.sentiment == "Negative"
    assert result.analysis.category == "Bug Report"
    assert result.analysis.summary == "Export fails when workspace has large files."
    assert result.analysis.model_name == "qwen2.5:1.5b"

    # Repeated analysis call does not call either provider or create duplicate records
    repeat = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini, ollama=ollama)
    assert repeat.analysis_status == "completed"
    assert gemini_calls == 4
    assert ollama_calls == 1

    # Forced re-analysis updates existing analysis row in place without duplicating
    forced = await analyze_feedback_by_id(
        TestingSessionLocal, fb.id, gemini, force=True, ollama=ollama
    )
    assert forced.analysis_status == "completed"
    assert db_session.scalar(select(func.count(Feedback.id))) == 1
    assert db_session.scalar(select(func.count(FeedbackAnalysis.id))) == 1


def test_gemini_timeout_falls_back_to_ollama(db_session, monkeypatch):
    asyncio.run(_run_gemini_timeout_falls_back_to_ollama(db_session, monkeypatch))


async def _run_gemini_timeout_falls_back_to_ollama(db_session, monkeypatch):
    async def fast_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("app.ai.gemini_service.asyncio.sleep", fast_sleep)

    product = _seed_product(db_session)
    fb, _ = save_feedback_item(
        db_session,
        product_id=product.id,
        source="desktop_api",
        content="Please add keyboard shortcuts for switching workspaces.",
    )

    ollama_calls = 0

    def gemini_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Gemini read timeout", request=request)

    def ollama_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal ollama_calls
        ollama_calls += 1
        return httpx.Response(
            200,
            json=_valid_ollama_response_payload(
                sentiment="Neutral",
                category="Feature Request",
                summary="User requests workspace switching keyboard shortcuts.",
            ),
        )

    settings = make_test_settings(
        gemini_api_key="test-key",
        ollama_base_url="http://localhost:11434",
        ollama_model="qwen2.5:1.5b",
    )
    gemini = GeminiService(settings, transport=httpx.MockTransport(gemini_timeout))
    ollama = OllamaService(settings, transport=httpx.MockTransport(ollama_handler))

    result = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini, ollama=ollama)
    assert ollama_calls == 1
    assert result.analysis_status == "completed"
    assert result.analysis.sentiment == "Neutral"
    assert result.analysis.category == "Feature Request"
    assert result.analysis.model_name == "qwen2.5:1.5b"


def test_ollama_malformed_json_and_invalid_values_handled_safely(db_session, monkeypatch):
    asyncio.run(_run_ollama_malformed_json_and_invalid_values(db_session, monkeypatch))


async def _run_ollama_malformed_json_and_invalid_values(db_session, monkeypatch):
    async def fast_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("app.ai.gemini_service.asyncio.sleep", fast_sleep)

    product = _seed_product(db_session)
    fb, _ = save_feedback_item(
        db_session,
        product_id=product.id,
        source="website_widget",
        content="Cannot save my profile photo.",
    )

    settings = make_test_settings(
        gemini_api_key="test-key",
        ollama_base_url="http://localhost:11434",
        ollama_model="qwen2.5:1.5b",
    )
    gemini_503 = GeminiService(
        settings,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(503, json={"error": {"message": "Overloaded"}})
        ),
    )

    # 1. Malformed JSON from Ollama
    bad_json_ollama = OllamaService(
        settings,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json={"message": {"content": "{not valid json"}})
        ),
    )
    res1 = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini_503, ollama=bad_json_ollama)
    assert res1.analysis_status == "failed"
    assert "malformed json" in res1.analysis_error.lower()
    assert res1.content == "Cannot save my profile photo."
    assert db_session.scalar(select(func.count(FeedbackAnalysis.id))) == 0

    # 2. Invalid enum / schema values from Ollama
    bad_schema_ollama = OllamaService(
        settings,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(
                200,
                json={
                    "message": {
                        "content": json.dumps(
                            {
                                "sentiment": "Angry",
                                "category": "General Feedback",
                                "summary": "Invalid enum sentiment.",
                            }
                        )
                    }
                },
            )
        ),
    )
    res2 = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini_503, ollama=bad_schema_ollama)
    assert res2.analysis_status == "failed"
    assert "schema validation" in res2.analysis_error.lower()
    assert db_session.scalar(select(func.count(FeedbackAnalysis.id))) == 0


def test_both_providers_fail_preserves_feedback_and_collection(client, test_settings, db_session, monkeypatch):
    async def fast_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr("app.ai.gemini_service.asyncio.sleep", fast_sleep)

    test_settings.gemini_api_key = "test-key"
    test_settings.ollama_base_url = "http://localhost:11434"
    test_settings.ollama_model = "qwen2.5:1.5b"

    def failing_gemini(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": {"message": "Gemini overloaded"}})

    def failing_ollama(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    monkeypatch.setattr(
        "app.routers.ingest.build_gemini_service",
        lambda s: GeminiService(s, transport=httpx.MockTransport(failing_gemini)),
    )
    monkeypatch.setattr(
        "app.services.analysis_service._ollama_from_gemini",
        lambda g: OllamaService(g._settings, transport=httpx.MockTransport(failing_ollama)),
    )

    reg = client.post(
        "/api/auth/register",
        json={"name": "Fallback Owner", "email": "fallback@example.com", "password": "Password123!"},
    ).json()
    headers = {"Authorization": f"Bearer {reg['access_token']}"}
    prod = client.post(
        "/api/products",
        headers=headers,
        json={
            "name": "FeedbackPulse",
            "description": "Feedback platform.",
            "product_type": "Website",
            "keywords": ["feedbackpulse"],
        },
    ).json()

    # Feedback ingestion still succeeds even when both Gemini and Ollama fail
    ingest = client.post(
        "/api/ingest/widget",
        headers={"X-Product-Token": prod["integration_token"]},
        json={"content": "Charts look crisp and fast!"},
    )
    assert ingest.status_code == 201
    feedback_id = ingest.json()["id"]

    stored = db_session.scalar(select(Feedback).where(Feedback.id == feedback_id))
    assert stored is not None
    assert stored.content == "Charts look crisp and fast!"
    assert stored.analysis_status == "failed"
    assert "503" in stored.analysis_error
    assert "ollama fallback also failed" in stored.analysis_error.lower()
    assert db_session.scalar(select(func.count(FeedbackAnalysis.id))) == 0


def test_non_retryable_gemini_error_does_not_fallback_to_ollama(db_session):
    asyncio.run(_run_non_retryable_no_fallback(db_session))


async def _run_non_retryable_no_fallback(db_session):
    product = _seed_product(db_session)
    fb, _ = save_feedback_item(
        db_session,
        product_id=product.id,
        source="website_widget",
        content="Testing 401 behavior.",
    )

    ollama_calls = 0

    def ollama_handler(_request: httpx.Request) -> httpx.Response:
        nonlocal ollama_calls
        ollama_calls += 1
        raise AssertionError("Ollama must not be called for non-retryable Gemini errors.")

    settings = make_test_settings(
        gemini_api_key="invalid-key",
        ollama_base_url="http://localhost:11434",
    )
    gemini_401 = GeminiService(
        settings,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(401, json={"error": {"message": "Invalid API key"}})
        ),
    )
    ollama = OllamaService(settings, transport=httpx.MockTransport(ollama_handler))

    res = await analyze_feedback_by_id(TestingSessionLocal, fb.id, gemini_401, ollama=ollama)
    assert res.analysis_status == "failed"
    assert "rejected credentials" in res.analysis_error.lower()
    assert ollama_calls == 0
