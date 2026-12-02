"""Feedback listing, filtering, pagination, and analysis retry endpoints."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import Settings, get_settings
from app.database import get_db
from app.models.feedback import Feedback
from app.models.product import Product
from app.models.user import User
from app.schemas.feedback import FeedbackItemResponse, FeedbackListResponse
from app.services.analysis_service import (
    analyze_feedback_by_id,
    build_gemini_service,
    session_factory_from_db,
)
from app.services.auth_service import get_current_user
from app.services.feedback_service import list_owner_feedback, serialize_feedback_item

router = APIRouter(prefix="/api/feedback", tags=["Feedback"])


@router.get("", response_model=FeedbackListResponse)
def get_feedback_list(
    product_id: Optional[int] = Query(default=None),
    source: Optional[str] = Query(default=None),
    sentiment: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    analysis_status: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FeedbackListResponse:
    """List feedback across the owner's products with filtering and pagination."""
    return list_owner_feedback(
        db,
        owner_id=current_user.id,
        product_id=product_id,
        source=source,
        sentiment=sentiment,
        category=category,
        analysis_status=analysis_status,
        page=page,
        page_size=page_size,
    )


@router.post("/{feedback_id}/retry-analysis", response_model=FeedbackItemResponse)
async def retry_feedback_analysis(
    feedback_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FeedbackItemResponse:
    """Retry Gemini AI analysis for an owned feedback item that failed or is pending."""
    feedback = db.scalar(
        select(Feedback)
        .join(Product, Product.id == Feedback.product_id)
        .options(joinedload(Feedback.analysis), joinedload(Feedback.product))
        .where(Feedback.id == feedback_id, Product.owner_id == current_user.id)
    )
    if feedback is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Feedback item not found.",
        )

    session_factory = session_factory_from_db(db)
    gemini = build_gemini_service(settings)
    updated = await analyze_feedback_by_id(session_factory, feedback.id, gemini, force=False)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Feedback item not found.",
        )
    return serialize_feedback_item(updated)

