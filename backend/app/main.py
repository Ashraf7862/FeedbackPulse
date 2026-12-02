"""FastAPI application entry point for Product Manager."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import SessionLocal
from app.routers import auth, dashboard, feedback, ingest, monitoring, products, widget
from app.services.scheduler_service import BackgroundScheduler
from app.utils.logging_config import configure_logging

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = PROJECT_ROOT / "frontend"


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = get_settings()
    configure_logging(debug=settings.debug)

    scheduler = BackgroundScheduler(SessionLocal, settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        scheduler.start()
        try:
            yield
        finally:
            await scheduler.stop()

    app = FastAPI(
        title=settings.app_name,
        description="AI-Powered Customer Feedback Monitoring Platform.",
        version="1.0.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def path_aware_cors(request: Request, call_next):
        """Apply open CORS on public embeddable ingest endpoints and restricted CORS elsewhere."""
        path = request.url.path
        origin = request.headers.get("origin")
        is_public_ingest = path.startswith("/api/ingest/") or path == "/widget.js"

        if request.method == "OPTIONS":
            headers = {}
            if is_public_ingest:
                headers["Access-Control-Allow-Origin"] = "*"
                headers["Access-Control-Allow-Methods"] = "POST, GET, OPTIONS"
                headers["Access-Control-Allow-Headers"] = "Content-Type, X-Product-Token"
                headers["Access-Control-Max-Age"] = "600"
                return Response(status_code=204, headers=headers)
            if origin and origin in settings.cors_origins_list:
                headers["Access-Control-Allow-Origin"] = origin
                headers["Vary"] = "Origin"
                headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, PUT, DELETE, OPTIONS"
                headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
                headers["Access-Control-Max-Age"] = "600"
                return Response(status_code=204, headers=headers)

        response = await call_next(request)
        if is_public_ingest:
            response.headers["Access-Control-Allow-Origin"] = "*"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Product-Token"
        elif origin and origin in settings.cors_origins_list:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
        return response

    @app.get("/health", tags=["Health"])
    def healthcheck() -> dict:
        """Basic liveness endpoint."""
        return {"status": "ok", "app": settings.app_name}

    app.include_router(auth.router)
    app.include_router(products.router)
    app.include_router(ingest.router)
    app.include_router(feedback.router)
    app.include_router(dashboard.router)
    app.include_router(monitoring.router)
    app.include_router(widget.router)

    if FRONTEND_DIR.exists():
        css_dir = FRONTEND_DIR / "css"
        js_dir = FRONTEND_DIR / "js"
        assets_dir = FRONTEND_DIR / "assets"
        if css_dir.exists():
            app.mount("/css", StaticFiles(directory=str(css_dir)), name="css")
        if js_dir.exists():
            app.mount("/js", StaticFiles(directory=str(js_dir)), name="js")
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/", include_in_schema=False)
        def serve_index():
            return FileResponse(str(FRONTEND_DIR / "index.html"))

    return app


app = create_app()

