"""Shared pytest fixtures backed by a real PostgreSQL test database."""

import os
import secrets

# Ensure test environment variables exist before importing app modules
TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://postgres@localhost:5432/product_manager_test",
)
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["JWT_SECRET_KEY"] = os.environ.get(
    "JWT_SECRET_KEY",
    "test-secret-key-" + secrets.token_hex(24),
)
os.environ["ENABLE_BACKGROUND_SCHEDULER"] = "false"
os.environ["GEMINI_API_KEY"] = os.environ.get("TEST_LIVE_GEMINI_API_KEY", "")
os.environ["OLLAMA_BASE_URL"] = ""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

import app.models  # noqa: F401
from app.config import Settings, get_settings
from app.database import Base, get_db
from app.main import create_app
from app.utils.rate_limiter import public_ingest_rate_limiter

test_engine = create_engine(TEST_DB_URL, pool_pre_ping=True, future=True)
TestingSessionLocal = sessionmaker(
    bind=test_engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


def make_test_settings(**overrides) -> Settings:
    """Create isolated Settings instance for tests."""
    defaults = dict(
        database_url=TEST_DB_URL,
        jwt_secret_key=os.environ["JWT_SECRET_KEY"],
        jwt_algorithm="HS256",
        jwt_access_token_expire_minutes=60,
        enable_background_scheduler=False,
        public_rate_limit_requests=30,
        public_rate_limit_window_seconds=60,
        gemini_api_key=None,
        gemini_model="gemini-3.6-flash",
        gemini_timeout_seconds=10.0,
        ollama_base_url=None,
        ollama_model="qwen2.5:1.5b",
        ollama_timeout_seconds=60.0,
    )
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture(scope="session", autouse=True)
def setup_test_schema():
    """Create a fresh PostgreSQL schema in product_manager_test for the test session."""
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(autouse=True)
def clean_database():
    """Truncate all application tables and reset rate limits between tests."""
    public_ingest_rate_limiter.reset()
    with test_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE feedback_analysis, feedback, product_summaries, "
                "collection_logs, platform_integrations, products, revoked_tokens, users "
                "RESTART IDENTITY CASCADE"
            )
        )
    yield


@pytest.fixture()
def db_session():
    """Provide a direct SQLAlchemy session bound to the test PostgreSQL database."""
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def test_settings():
    """Default per-test settings object (mutable via overrides in individual tests)."""
    return make_test_settings()


@pytest.fixture()
def client(test_settings):
    """FastAPI TestClient wired to the PostgreSQL test database and isolated settings."""
    app = create_app()

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    with TestClient(app) as test_client:
        yield test_client

