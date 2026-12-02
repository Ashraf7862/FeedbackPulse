"""Service coordinating Gemini AI feedback analysis and product-level summaries."""

import logging
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, sessionmaker

from app.ai.gemini_service import (
    GeminiInvalidResponseError,
    GeminiNotConfiguredError,
    GeminiService,
    GeminiServiceError,
)
from app.ai.ollama_service import OllamaService, OllamaServiceError
from app.config import Settings, get_settings
from app.models.feedback import Feedback
from app.models.feedback_analysis import FeedbackAnalysis
from app.models.product import Product
from app.models.product_summary import ProductSummary

logger = logging.getLogger(__name__)

MIN_FEEDBACK_FOR_SUMMARY = 3


def _load_feedback_with_relations(db: Session, feedback_id: int) -> Optional[Feedback]:
    return db.scalar(
        select(Feedback)
        .options(joinedload(Feedback.analysis), joinedload(Feedback.product))
        .where(Feedback.id == feedback_id)
    )


def _mark_analysis_failed(
    session_factory: sessionmaker,
    feedback_id: int,
    error_message: str,
) -> Optional[Feedback]:
    with session_factory() as db:
        fb = db.scalar(select(Feedback).where(Feedback.id == feedback_id))
        if fb is not None:
            fb.analysis_status = "failed"
            fb.analysis_error = error_message
            db.commit()
            db.expire_all()
            return _load_feedback_with_relations(db, feedback_id)
        return None


async def analyze_feedback_by_id(
    session_factory: sessionmaker,
    feedback_id: int,
    gemini: GeminiService,
    *,
    force: bool = False,
    ollama: Optional[OllamaService] = None,
) -> Optional[Feedback]:
    """Analyze a stored feedback item using Gemini AI with local Ollama fallback.

    - Skips already completed items unless `force=True`.
    - Falls back to local Ollama only on retryable Gemini runtime/API errors.
    - Keeps the original feedback intact and records clear errors if providers fail.
    """
    with session_factory() as db:
        feedback = _load_feedback_with_relations(db, feedback_id)
        if feedback is None:
            return None

        if feedback.analysis_status == "completed" and feedback.analysis is not None and not force:
            return feedback

        product_name = feedback.product.name if feedback.product else "Product"
        product_type = feedback.product.product_type if feedback.product else "Software"
        source = feedback.source
        content = feedback.content

        feedback.analysis_status = "processing"
        feedback.analysis_attempts += 1
        feedback.analysis_error = None
        db.commit()

    ollama_client = ollama if ollama is not None else _ollama_from_gemini(gemini)
    used_model_name = gemini.model_name

    try:
        ai_result = await gemini.analyze_feedback(
            product_name=product_name,
            product_type=product_type,
            source=source,
            content=content,
        )
    except GeminiServiceError as exc:
        should_fallback = (
            exc.is_retryable
            and not isinstance(exc, (GeminiNotConfiguredError, GeminiInvalidResponseError))
            and ollama_client.is_configured()
        )
        if not should_fallback:
            logger.warning("Gemini analysis failed for feedback_id=%s: %s", feedback_id, exc.user_message)
            return _mark_analysis_failed(session_factory, feedback_id, exc.user_message)

        logger.warning(
            "Gemini failed for feedback_id=%s (%s); falling back to Ollama model=%s",
            feedback_id,
            exc.user_message,
            ollama_client.model_name,
        )
        try:
            ai_result = await ollama_client.analyze_feedback(
                product_name=product_name,
                product_type=product_type,
                source=source,
                content=content,
            )
            used_model_name = ollama_client.model_name
        except OllamaServiceError as ollama_exc:
            logger.warning(
                "Ollama fallback failed for feedback_id=%s: %s",
                feedback_id,
                ollama_exc.user_message,
            )
            combined_error = f"{exc.user_message} Ollama fallback also failed: {ollama_exc.user_message}"
            return _mark_analysis_failed(session_factory, feedback_id, combined_error)
    except Exception as exc:  # Defensive fallback so background jobs never crash silently
        logger.exception("Unexpected error during Gemini analysis for feedback_id=%s", feedback_id)
        return _mark_analysis_failed(
            session_factory,
            feedback_id,
            f"Unexpected analysis error: {exc.__class__.__name__}",
        )

    now = datetime.now(timezone.utc)
    with session_factory() as db:
        fb = db.scalar(
            select(Feedback)
            .options(joinedload(Feedback.analysis))
            .where(Feedback.id == feedback_id)
        )
        if fb is None:
            return None

        _apply_analysis_result(fb, ai_result, used_model_name, now)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            fb = db.scalar(
                select(Feedback)
                .options(joinedload(Feedback.analysis))
                .where(Feedback.id == feedback_id)
            )
            if fb is None:
                return None
            _apply_analysis_result(fb, ai_result, used_model_name, now)
            db.commit()
        db.expire_all()
        return _load_feedback_with_relations(db, feedback_id)


def _apply_analysis_result(fb: Feedback, ai_result, model_name: str, analyzed_at: datetime) -> None:
    if fb.analysis is not None:
        fb.analysis.sentiment = ai_result.sentiment
        fb.analysis.category = ai_result.category
        fb.analysis.summary = ai_result.summary.strip()
        fb.analysis.model_name = model_name
        fb.analysis.analyzed_at = analyzed_at
    else:
        fb.analysis = FeedbackAnalysis(
            feedback_id=fb.id,
            sentiment=ai_result.sentiment,
            category=ai_result.category,
            summary=ai_result.summary.strip(),
            model_name=model_name,
            analyzed_at=analyzed_at,
        )
    fb.analysis_status = "completed"
    fb.analysis_error = None


async def analyze_pending_for_product(
    session_factory: sessionmaker,
    product_id: int,
    gemini: GeminiService,
    *,
    include_failed: bool = True,
    limit: int = 20,
    ollama: Optional[OllamaService] = None,
) -> Dict[str, int]:
    """Analyze pending (and optionally failed) feedback items for a product."""
    statuses = ["pending", "failed"] if include_failed else ["pending"]
    with session_factory() as db:
        feedback_ids = list(
            db.scalars(
                select(Feedback.id)
                .where(Feedback.product_id == product_id, Feedback.analysis_status.in_(statuses))
                .order_by(Feedback.collected_at.desc(), Feedback.id.desc())
                .limit(limit)
            ).all()
        )

    processed = 0
    succeeded = 0
    failed = 0
    for fid in feedback_ids:
        processed += 1
        result = await analyze_feedback_by_id(session_factory, fid, gemini, ollama=ollama)
        if result is not None and result.analysis_status == "completed":
            succeeded += 1
        else:
            failed += 1
            # Stop early if key missing or quota exhausted to avoid burning failing requests
            if result is not None and result.analysis_error and (
                "not configured" in result.analysis_error.lower()
                or "quota" in result.analysis_error.lower()
            ):
                break

    return {"processed": processed, "succeeded": succeeded, "failed": failed}


async def generate_product_summary(
    session_factory: sessionmaker,
    product_id: int,
    gemini: GeminiService,
) -> ProductSummary:
    """Generate and persist a product-level AI summary from stored analyzed feedback."""
    with session_factory() as db:
        product = db.scalar(select(Product).where(Product.id == product_id))
        if product is None:
            raise ValueError(f"Product {product_id} not found.")

        analyzed_items = db.scalars(
            select(Feedback)
            .options(joinedload(Feedback.analysis))
            .where(Feedback.product_id == product_id, Feedback.analysis_status == "completed")
            .order_by(Feedback.collected_at.desc(), Feedback.id.desc())
            .limit(60)
        ).all()
        analyzed_count = int(
            db.scalar(
                select(func.count(Feedback.id)).where(
                    Feedback.product_id == product_id,
                    Feedback.analysis_status == "completed",
                )
            )
            or 0
        )

        if analyzed_count < MIN_FEEDBACK_FOR_SUMMARY:
            summary = _upsert_summary_record(
                db,
                product_id=product_id,
                overall_sentiment=None,
                summary_text=(
                    f"Insufficient analyzed feedback ({analyzed_count} of {MIN_FEEDBACK_FOR_SUMMARY} "
                    "minimum items) to determine reliable product trends. Collect and analyze more "
                    "feedback before generating a product-level summary."
                ),
                common_complaints=[],
                requested_features=[],
                repeated_issues=[],
                positive_highlights=[],
                important_trends=[],
                feedback_count_snapshot=analyzed_count,
                status="insufficient_data",
                error_message=None,
                model_name=None,
                generated_at=None,
            )
            db.commit()
            db.refresh(summary)
            return summary

        sentiment_counts = {"Positive": 0, "Negative": 0, "Neutral": 0}
        category_counts = {"Bug Report": 0, "Feature Request": 0, "General Feedback": 0}
        snippets: List[Dict[str, str]] = []
        for fb in analyzed_items:
            if fb.analysis is None:
                continue
            sentiment_counts[fb.analysis.sentiment] = sentiment_counts.get(fb.analysis.sentiment, 0) + 1
            category_counts[fb.analysis.category] = category_counts.get(fb.analysis.category, 0) + 1
            snippets.append(
                {
                    "source": fb.source,
                    "sentiment": fb.analysis.sentiment,
                    "category": fb.analysis.category,
                    "summary": fb.analysis.summary,
                    "excerpt": fb.content.strip()[:300],
                }
            )

        stats = {
            "total_analyzed_feedback": analyzed_count,
            "sentiment_distribution": sentiment_counts,
            "category_distribution": category_counts,
        }
        product_name = product.name
        product_type = product.product_type

    try:
        output = await gemini.generate_product_summary(
            product_name=product_name,
            product_type=product_type,
            stats=stats,
            feedback_items=snippets,
        )
    except GeminiServiceError as exc:
        with session_factory() as db:
            existing = db.scalar(select(ProductSummary).where(ProductSummary.product_id == product_id))
            if existing is not None and existing.status == "completed":
                existing.error_message = f"Refresh failed: {exc.user_message}"
                db.commit()
                db.refresh(existing)
                return existing
            summary = _upsert_summary_record(
                db,
                product_id=product_id,
                overall_sentiment=None,
                summary_text="Unable to generate product summary right now.",
                common_complaints=[],
                requested_features=[],
                repeated_issues=[],
                positive_highlights=[],
                important_trends=[],
                feedback_count_snapshot=analyzed_count,
                status="failed",
                error_message=exc.user_message,
                model_name=gemini.model_name,
                generated_at=None,
            )
            db.commit()
            db.refresh(summary)
            return summary

    now = datetime.now(timezone.utc)
    with session_factory() as db:
        summary = _upsert_summary_record(
            db,
            product_id=product_id,
            overall_sentiment=output.overall_sentiment,
            summary_text=output.summary_text.strip(),
            common_complaints=output.common_complaints,
            requested_features=output.requested_features,
            repeated_issues=output.repeated_issues,
            positive_highlights=output.positive_highlights,
            important_trends=output.important_trends,
            feedback_count_snapshot=analyzed_count,
            status="completed",
            error_message=None,
            model_name=gemini.model_name,
            generated_at=now,
        )
        db.commit()
        db.refresh(summary)
        return summary


def _upsert_summary_record(db: Session, *, product_id: int, **fields) -> ProductSummary:
    existing = db.scalar(select(ProductSummary).where(ProductSummary.product_id == product_id))
    if existing is None:
        summary = ProductSummary(product_id=product_id, **fields)
        db.add(summary)
        return summary

    for key, value in fields.items():
        setattr(existing, key, value)
    return existing


def session_factory_from_db(db: Session) -> sessionmaker:
    """Create a sessionmaker bound to the same engine as the active request session."""
    return sessionmaker(
        bind=db.get_bind(),
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


def _ollama_from_gemini(gemini: GeminiService) -> OllamaService:
    settings = getattr(gemini, "_settings", None) or get_settings()
    return OllamaService(settings)


def build_gemini_service(settings: Settings) -> GeminiService:
    """Instantiate default GeminiService from settings."""
    return GeminiService(settings)


def build_ollama_service(settings: Settings) -> OllamaService:
    """Instantiate default OllamaService from settings."""
    return OllamaService(settings)
