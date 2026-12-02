"""Product CRUD, token rotation, collection trigger, and AI summary endpoints."""

from typing import List

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models.user import User
from app.schemas.feedback import ProductSummaryResponse
from app.schemas.monitoring import ProductCollectionRunResponse
from app.schemas.product import (
    ProductCreateRequest,
    ProductDetailResponse,
    ProductResponse,
    ProductUpdateRequest,
    RotateTokenResponse,
)
from app.services.analysis_service import (
    analyze_pending_for_product,
    build_gemini_service,
    generate_product_summary,
    session_factory_from_db,
)
from app.services.auth_service import get_current_user
from app.services.collection_service import collect_external_feedback_for_product
from app.services.feedback_service import serialize_product_summary
from app.services.product_service import (
    create_product,
    delete_product,
    get_owned_product,
    get_product_detail,
    list_owner_products,
    rotate_product_token,
    update_product,
)

router = APIRouter(prefix="/api/products", tags=["Products"])


def _request_base_url(request: Request) -> str:
    return str(request.base_url).rstrip("/")


@router.get("", response_model=List[ProductResponse])
def list_products(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ProductResponse]:
    """List all products owned by the authenticated user."""
    return list_owner_products(db, current_user.id)


@router.post("", response_model=ProductDetailResponse, status_code=status.HTTP_201_CREATED)
def create_owner_product(
    payload: ProductCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProductDetailResponse:
    """Register a new product for the authenticated product owner."""
    product = create_product(db, current_user.id, payload, settings)
    return get_product_detail(db, product, settings, _request_base_url(request))


@router.get("/{product_id}", response_model=ProductDetailResponse)
def get_owner_product_detail(
    product_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProductDetailResponse:
    """Retrieve details, integration snippets, charts, and summary for an owned product."""
    product = get_owned_product(db, product_id, current_user.id)
    return get_product_detail(db, product, settings, _request_base_url(request))


@router.patch("/{product_id}", response_model=ProductDetailResponse)
def update_owner_product(
    product_id: int,
    payload: ProductUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProductDetailResponse:
    """Update an owned product's metadata or keywords."""
    product = get_owned_product(db, product_id, current_user.id)
    updated = update_product(db, product, payload)
    return get_product_detail(db, updated, settings, _request_base_url(request))


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_owner_product(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete an owned product and all associated feedback."""
    product = get_owned_product(db, product_id, current_user.id)
    delete_product(db, product)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{product_id}/rotate-token", response_model=RotateTokenResponse)
def rotate_token(
    product_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RotateTokenResponse:
    """Rotate a product's public integration token immediately invalidating the previous one."""
    product = get_owned_product(db, product_id, current_user.id)
    return rotate_product_token(db, product, settings, _request_base_url(request))


@router.post("/{product_id}/collect", response_model=ProductCollectionRunResponse)
async def collect_for_product(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProductCollectionRunResponse:
    """Run supported external platform collection for an owned product."""
    get_owned_product(db, product_id, current_user.id)
    session_factory = session_factory_from_db(db)
    gemini = build_gemini_service(settings)
    outcomes = await collect_external_feedback_for_product(
        session_factory,
        product_id,
        settings,
        gemini=gemini,
        run_analysis=True,
    )
    return ProductCollectionRunResponse(product_id=product_id, outcomes=outcomes)


@router.post("/{product_id}/analyze")
async def analyze_product_feedback(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Trigger Gemini AI analysis for pending or failed feedback items of a product."""
    get_owned_product(db, product_id, current_user.id)
    session_factory = session_factory_from_db(db)
    gemini = build_gemini_service(settings)
    stats = await analyze_pending_for_product(session_factory, product_id, gemini)
    return {"product_id": product_id, **stats}


@router.post("/{product_id}/summary", response_model=ProductSummaryResponse)
async def refresh_product_summary(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProductSummaryResponse:
    """Generate or refresh the stored Gemini product-level summary."""
    get_owned_product(db, product_id, current_user.id)
    session_factory = session_factory_from_db(db)
    gemini = build_gemini_service(settings)
    summary = await generate_product_summary(session_factory, product_id, gemini)
    return serialize_product_summary(product_id, summary)

