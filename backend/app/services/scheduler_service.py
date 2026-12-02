"""Lightweight asyncio background scheduler for periodic collection and AI analysis."""

import asyncio
import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.ai.gemini_service import GeminiService
from app.config import Settings
from app.models.feedback import Feedback
from app.models.product import Product
from app.services.analysis_service import analyze_feedback_by_id
from app.services.collection_service import collect_external_feedback_for_product, sync_platform_statuses

logger = logging.getLogger(__name__)


class BackgroundScheduler:
    """Simple in-process periodic worker using asyncio (no Redis or Celery required)."""

    def __init__(self, session_factory: sessionmaker, settings: Settings) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        """Start background scheduling loop if enabled."""
        if not self._settings.enable_background_scheduler:
            logger.info("Background scheduler disabled by configuration.")
            return
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop(), name="pm-scheduler")
            logger.info(
                "Background scheduler started (collection interval: %s min).",
                self._settings.collection_interval_minutes,
            )

    async def stop(self) -> None:
        """Gracefully stop background loop on application shutdown."""
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run_loop(self) -> None:
        interval_seconds = max(60, self._settings.collection_interval_minutes * 60)
        # Initial configuration sync at startup without hitting external quotas immediately
        try:
            with self._session_factory() as db:
                sync_platform_statuses(db, self._settings)
        except Exception:
            logger.exception("Failed initial platform status sync.")

        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval_seconds)
                break
            except asyncio.TimeoutError:
                await self.run_once()

    async def run_once(self) -> None:
        """Execute one collection + pending-analysis sweep across registered products."""
        gemini = GeminiService(self._settings)
        try:
            with self._session_factory() as db:
                product_ids = list(db.scalars(select(Product.id)).all())

            for pid in product_ids:
                if self._stop_event.is_set():
                    break
                await collect_external_feedback_for_product(
                    self._session_factory,
                    pid,
                    self._settings,
                    gemini=gemini,
                    run_analysis=True,
                )

            if gemini.is_configured():
                with self._session_factory() as db:
                    pending_ids = list(
                        db.scalars(
                            select(Feedback.id)
                            .where(Feedback.analysis_status == "pending")
                            .order_by(Feedback.collected_at.asc())
                            .limit(15)
                        ).all()
                    )
                for fid in pending_ids:
                    if self._stop_event.is_set():
                        break
                    fb = await analyze_feedback_by_id(self._session_factory, fid, gemini)
                    if fb is not None and fb.analysis_error and "quota" in fb.analysis_error.lower():
                        break
        except Exception:
            logger.exception("Error during scheduled collection/analysis cycle.")

