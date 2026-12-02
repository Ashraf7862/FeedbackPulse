# FeedbackPulse

**FeedbackPulse** — *AI-Powered Customer Feedback Monitoring Platform*.

FeedbackPulse lets product owners register their software products (websites, Android apps, iOS apps, or desktop applications), collect feedback directly from embeddable website widgets and mobile/desktop REST APIs as well as supported external platforms, and use **Google Gemini AI** (with optional local **Ollama** fallback) to classify sentiment, categorize issues, summarize individual feedback items, and generate product-level insights.

---

## Core Architecture & Responsibilities

- **Feedback Collection** and **AI Analysis** are cleanly separated:
  - Direct ingestion endpoints (`POST /api/ingest/widget`, `POST /api/ingest/app`) and modular external platform integrations (`reddit.py`, `youtube.py`, `instagram.py`, `facebook.py`) validate, deduplicate, and store feedback in PostgreSQL.
  - Gemini AI (`backend/app/ai/gemini_service.py`) analyzes stored feedback asynchronously after collection, validating structured JSON responses with Pydantic and persisting results in PostgreSQL so dashboard views never re-run Gemini on every page load.
- **External Integration Honesty**:
  - Only official APIs and permitted endpoints are implemented.
  - Missing credentials, Meta App Review restrictions, or API quota limits are surfaced transparently on the **Monitoring Status** page without breaking the rest of the application.

---

## Technology Stack

- **Backend**: Python, FastAPI, SQLAlchemy 2 ORM, Pydantic, Alembic, JWT (`PyJWT`), `bcrypt`, `cryptography`, `httpx`
- **Database**: PostgreSQL
- **AI**: Google Gemini API (REST `generateContent` with structured JSON output; configurable via `GEMINI_MODEL` and `GEMINI_API_KEY`)
- **Frontend**: HTML, CSS, Vanilla JavaScript (zero frontend frameworks)

---

## Folder Structure

```text
product_manager/
├── backend/
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   │       └── 0001_initial_schema.py
│   ├── alembic.ini
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── routers/
│   │   ├── services/
│   │   ├── integrations/
│   │   │   ├── base.py
│   │   │   ├── reddit.py
│   │   │   ├── youtube.py
│   │   │   ├── instagram.py
│   │   │   └── facebook.py
│   │   ├── ai/
│   │   │   └── gemini_service.py
│   │   └── utils/
│   ├── tests/
│   └── requirements.txt
├── frontend/
│   ├── index.html
│   ├── css/
│   │   └── styles.css
│   ├── js/
│   │   ├── api.js
│   │   ├── auth.js
│   │   ├── charts.js
│   │   ├── pages.js
│   │   └── app.js
│   └── assets/
│       └── logo.svg
├── .env.example
├── .gitignore
└── README.md
```

---

## Setup Instructions

### 1. Prerequisites

- Python 3.11+ (verified with Python 3.14)
- PostgreSQL 14+ (verified with PostgreSQL 16)

### 2. Create Virtual Environment & Install Dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

*(Or using `uv`: `uv venv .venv && uv pip install --python .venv/bin/python -r backend/requirements.txt`)*

### 3. Configure PostgreSQL Database

Ensure PostgreSQL is running locally, then create the application database (and optional test database):

```bash
createdb -h localhost -U postgres product_manager
createdb -h localhost -U postgres product_manager_test
```

### 4. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
```

Generate a strong JWT secret key:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Key environment variables:

| Variable | Required | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | Yes | PostgreSQL connection URL (e.g., `postgresql+psycopg://postgres:your_password@localhost:5432/product_manager`) |
| `JWT_SECRET_KEY` | Yes | Signing key for JWT authentication and encrypted product token retrieval |
| `GEMINI_API_KEY` | Recommended | Google Gemini API key (backend-only) |
| `GEMINI_MODEL` | Yes | Gemini Flash model ID (e.g., `gemini-3.6-flash`, `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-3-flash-preview`) |
| `ENABLE_BACKGROUND_SCHEDULER` | Optional | Set `true` to run periodic background collection & pending analysis |
| `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT` | Optional | Reddit OAuth 2.0 client credentials |
| `YOUTUBE_API_KEY` | Optional | YouTube Data API v3 key |
| `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_BUSINESS_ACCOUNT_ID` | Optional | Meta Graph API Business/Creator credentials |
| `FACEBOOK_PAGE_ACCESS_TOKEN`, `FACEBOOK_PAGE_ID` | Optional | Facebook Page access token and Page ID |

### 5. Run Database Migrations

```bash
cd backend
alembic upgrade head
```

---

## Gemini API Setup

1. Sign in to [Google AI Studio](https://aistudio.google.com/apikey) and generate an API key.
2. Set `GEMINI_API_KEY` in `.env`.
3. Set `GEMINI_MODEL` in `.env` to a currently supported Gemini Flash model with an available free tier (for example `gemini-3.6-flash`, `gemini-3.8-flash`, `gemini-3.5-flash-lite`, or `gemini-3-flash-preview`).
4. Keep `GEMINI_API_KEY` strictly in `.env` on the backend; it is never exposed to frontend JavaScript.

---

## Running the Application Locally

### Backend + Integrated Frontend (Recommended)

From the `backend/` directory:

```bash
cd backend
../.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Then open **http://localhost:8000** in your browser.
API interactive docs are available at **http://localhost:8000/docs**.

### Optional: Serving Frontend Separately

If you serve `frontend/` on another port (for example `python3 -m http.server 3000` inside `frontend/`), add `http://localhost:3000` to `CORS_ORIGINS` in `.env`.

---

## Direct Feedback Integration

### Website Feedback Widget

Every registered product receives a unique write-only integration token. Open **My Products -> View Details** to copy the embed snippet:

```html
<script
  src="http://localhost:8000/widget.js"
  data-product-token="YOUR_PRODUCT_TOKEN"
  data-position="bottom-right"
  defer
></script>
```

### Mobile & Desktop REST API

Send feedback directly from Android, iOS, or desktop applications to `POST /api/ingest/app`:

```bash
curl -X POST "http://localhost:8000/api/ingest/app" \
  -H "Content-Type: application/json" \
  -H "X-Product-Token: YOUR_PRODUCT_TOKEN" \
  -d '{
    "platform": "mobile_api",
    "content": "App freezes briefly when switching tabs on iOS.",
    "external_id": "mobile-feedback-uuid-001",
    "author_name": "Mobile User"
  }'
```

- Supported `platform` values: `"mobile_api"`, `"desktop_api"`.
- Passing an `external_id` enables idempotent deduplication if the client retries after a network failure.
- Both public ingestion endpoints enforce rate limiting (`429 Too Many Requests` with `Retry-After`).

---

## External Platform Credentials & Known Limitations

External platform APIs are configured centrally by administrators on the backend; product owners never enter social media API keys.

1. **Reddit (`reddit.py`)**
   - Uses OAuth 2.0 `client_credentials` (`https://www.reddit.com/api/v1/access_token` + `https://oauth.reddit.com/search`).
   - **Limitations**: Unauthenticated `.json` scraping is blocked by Reddit (`403`). Requires `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, a descriptive `REDDIT_USER_AGENT`, and compliance with Reddit's Responsible Builder Policy (free tier is rate-limited to 100 QPM for approved non-commercial clients).
2. **YouTube (`youtube.py`)**
   - Uses YouTube Data API v3 (`search.list` + `commentThreads.list`, or direct video comment lookup if `product_url` is a YouTube video link).
   - **Limitations**: Standard Google Cloud projects have a default quota of 10,000 units/day, with `search.list` capped in a dedicated bucket of 100 search calls/day. Videos with disabled comments return `commentsDisabled` and are skipped.
3. **Instagram (`instagram.py`)**
   - Uses Meta's Instagram Graph API (`GET /{ig_business_account_id}/media` and `GET /{media_id}/comments`).
   - **Limitations**: Meta **does not permit arbitrary public keyword/comment searches** across Instagram. Collection only works for an authorized Instagram **Business or Creator** account linked to a Meta App with `instagram_basic` and `instagram_manage_comments` permissions (and Business Verification for public hashtag discovery). Personal accounts are not supported.
4. **Facebook (`facebook.py`)**
   - Uses Meta's Facebook Graph API (`GET /{page_id}/posts` and `GET /{post_id}/comments`).
   - **Limitations**: Meta **does not permit unrestricted public post/comment searches** across Facebook. Reading comments requires a managed Page token (`pages_read_engagement`) or Meta App Review approval for **Page Public Content Access (PPCA)**.

---

## Running Tests

Ensure the test PostgreSQL database (`product_manager_test`) exists, then run:

```bash
cd backend
../.venv/bin/pytest -v
```

