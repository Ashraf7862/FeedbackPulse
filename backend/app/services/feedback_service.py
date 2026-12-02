"""Feedback storage, deduplication, and filtered querying service."""

import math
from datetime import datetime, timezone
from typing import Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.feedback import Feedback
from app.models.feedback_analysis import FeedbackAnalysis
from app.models.product import Product
from app.models.product_summary import ProductSummary
from app.schemas.feedback import (
    FeedbackAnalysisResponse,
    FeedbackItemResponse,
    FeedbackListResponse,
    ProductSummaryResponse,
)
from app.utils.security import hash_content


def serialize_feedback_item(item: Feedback) -> FeedbackItemResponse:
    """Convert an ORM Feedback record (and optional analysis) into an API schema."""
    analysis_schema = None
    if item.analysis is not None:
        analysis_schema = FeedbackAnalysisResponse(
            id=item.analysis.id,
            sentiment=item.analysis.sentiment,
            category=item.analysis.category,
            summary=item.analysis.summary,
            analyzed_at=item.analysis.analyzed_at,
            model_name=item.analysis.model_name,
        )

    return FeedbackItemResponse(
        id=item.id,
        product_id=item.product_id,
        product_name=item.product.name if item.product else "",
        source=item.source,
        external_id=item.external_id,
        content=item.content,
        source_url=item.source_url,
        author_name=item.author_name,
        author_handle=item.author_handle,
        original_created_at=item.original_created_at,
        collected_at=item.collected_at,
        analysis_status=item.analysis_status,
        analysis_error=item.analysis_error,
        analysis_attempts=item.analysis_attempts,
        analysis=analysis_schema,
    )


def serialize_product_summary(
    product_id: int,
    summary: Optional[ProductSummary],
) -> ProductSummaryResponse:
    """Serialize stored ProductSummary or return a truthful ungenerated placeholder."""
    if summary is None:
        return ProductSummaryResponse(
            product_id=product_id,
            overall_sentiment=None,
            summary_text="No AI summary has been generated yet. Click 'Generate / Refresh AI Summary' after feedback is analyzed.",
            common_complaints=[],
            requested_features=[],
            repeated_issues=[],
            positive_highlights=[],
            important_trends=[],
            feedback_count_snapshot=0,
            status="pending",
        )
    return ProductSummaryResponse.model_validate(summary)


def save_feedback_item(
    db: Session,
    *,
    product_id: int,
    source: str,
    content: str,
    external_id: Optional[str] = None,
    source_url: Optional[str] = None,
    author_name: Optional[str] = None,
    author_handle: Optional[str] = None,
    original_created_at: Optional[datetime] = None,
) -> Tuple[Feedback, bool]:
    """Persist a feedback item with deduplication by (product_id, source, external_id).

    Returns (feedback_record, is_new). If an item with the same external_id already
    exists for the product and source, returns (existing_record, False).
    """
    clean_external_id = external_id.strip() if external_id else None
    if clean_external_id:
        existing = db.scalar(
            select(Feedback).where(
                Feedback.product_id == product_id,
                Feedback.source == source,
                Feedback.external_id == clean_external_id,
            )
        )
        if existing is not None:
            return existing, False

    record = Feedback(
        product_id=product_id,
        source=source,
        external_id=clean_external_id,
        content=content.strip(),
        content_hash=hash_content(content),
        source_url=source_url,
        author_name=author_name,
        author_handle=author_handle,
        original_created_at=original_created_at,
        collected_at=datetime.now(timezone.utc),
        analysis_status="pending",
    )
    db.add(record)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if clean_external_id:
            existing = db.scalar(
                select(Feedback).where(
                    Feedback.product_id == product_id,
                    Feedback.source == source,
                    Feedback.external_id == clean_external_id,
                )
            )
            if existing is not None:
                return existing, False
        raise

    db.refresh(record)
    return record, True


def list_owner_feedback(
    db: Session,
    *,
    owner_id: int,
    product_id: Optional[int] = None,
    source: Optional[str] = None,
    sentiment: Optional[str] = None,
    category: Optional[str] = None,
    analysis_status: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> FeedbackListResponse:
    """List feedback items owned by the authenticated user with filters and pagination."""
    base_query = (
        select(Feedback)
        .join(Product, Product.id == Feedback.product_id)
        .outerjoin(FeedbackAnalysis, FeedbackAnalysis.feedback_id == Feedback.id)
        .where(Product.owner_id == owner_id)
    )

    if product_id is not None:
        base_query = base_query.where(Feedback.product_id == product_id)
    if source:
        base_query = base_query.where(Feedback.source == source)
    if sentiment:
        base_query = base_query.where(FeedbackAnalysis.sentiment == sentiment)
    if category:
        base_query = base_query.where(FeedbackAnalysis.category == category)
    if analysis_status:
        base_query = base_query.where(Feedback.analysis_status == analysis_status)

    total = int(db.scalar(select(func.count()).select_from(base_query.subquery())) or 0)
    total_pages = max(1, math.ceil(total / page_size))
    offset = (page - 1) * page_size

    items = db.scalars(
        base_query.options(joinedload(Feedback.analysis), joinedload(Feedback.product))
        .order_by(Feedback.collected_at.desc(), Feedback.id.desc())
        .offset(offset)
        .limit(page_size)
    ).all()

    return FeedbackListResponse(
        items=[serialize_feedback_item(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )

