"""Public direct feedback ingestion endpoints for website widget and mobile/desktop apps."""

from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.schemas.feedback import (
    AppFeedbackIngestRequest,
    FeedbackIngestResponse,
    WidgetFeedbackRequest,
)
from app.services.analysis_service import (
    analyze_feedback_by_id,
    build_gemini_service,
    session_factory_from_db,
)
from app.services.feedback_service import save_feedback_item
from app.services.product_service import get_product_by_token
from app.utils.rate_limiter import public_ingest_rate_limiter
from app.utils.security import hash_integration_token

router = APIRouter(prefix="/api/ingest", tags=["Direct Feedback Ingestion"])


def _client_ip(request: Request) -> str:
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _authorize_and_rate_limit(
    request: Request,
    token: Optional[str],
    db: Session,
    settings: Settings,
):
    if not token or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Product-Token header.",
        )

    rate_key = f"{_client_ip(request)}:{hash_integration_token(token)[:16]}"
    allowed, retry_after = public_ingest_rate_limiter.check(
        rate_key,
        max_requests=settings.public_rate_limit_requests,
        window_seconds=settings.public_rate_limit_window_seconds,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please wait before submitting more feedback.",
            headers={"Retry-After": str(retry_after)},
        )

    product = get_product_by_token(db, token)
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid product integration token.",
        )
    return product


@router.post(
    "/widget",
    response_model=FeedbackIngestResponse,
    status_code=status.HTTP_201_CREATED,
)
def ingest_widget_feedback(
    payload: WidgetFeedbackRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    x_product_token: Optional[str] = Header(default=None, alias="X-Product-Token"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FeedbackIngestResponse:
    """Receive customer feedback submitted from the embeddable website widget."""
    product = _authorize_and_rate_limit(request, x_product_token, db, settings)

    record, is_new = save_feedback_item(
        db,
        product_id=product.id,
        source="website_widget",
        content=payload.content,
        source_url=payload.page_url,
        author_name=payload.author_name,
    )

    if is_new:
        background_tasks.add_task(
            analyze_feedback_by_id,
            session_factory_from_db(db),
            record.id,
            build_gemini_service(settings),
        )

    return FeedbackIngestResponse(
        id=record.id,
        product_id=product.id,
        source=record.source,
        analysis_status=record.analysis_status,
        duplicate=not is_new,
        message="Thank you! Your feedback has been received.",
    )


@router.post(
    "/app",
    response_model=FeedbackIngestResponse,
    status_code=status.HTTP_201_CREATED,
)
def ingest_app_feedback(
    payload: AppFeedbackIngestRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    x_product_token: Optional[str] = Header(default=None, alias="X-Product-Token"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FeedbackIngestResponse:
    """Receive customer feedback submitted from mobile or desktop applications."""
    product = _authorize_and_rate_limit(request, x_product_token, db, settings)

    record, is_new = save_feedback_item(
        db,
        product_id=product.id,
        source=payload.platform,
        content=payload.content,
        external_id=payload.external_id,
        source_url=payload.source_url,
        author_name=payload.author_name,
        original_created_at=payload.original_created_at,
    )

    if is_new:
        background_tasks.add_task(
            analyze_feedback_by_id,
            session_factory_from_db(db),
            record.id,
            build_gemini_service(settings),
        )

    return FeedbackIngestResponse(
        id=record.id,
        product_id=product.id,
        source=record.source,
        analysis_status=record.analysis_status,
        duplicate=not is_new,
        message=(
            "Duplicate feedback ignored; existing record returned."
            if not is_new
            else "Feedback accepted for processing."
        ),
    )

