"""Product CRUD, ownership enforcement, and integration snippet generation."""

from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.config import Settings
from app.models.feedback import Feedback
from app.models.feedback_analysis import FeedbackAnalysis
from app.models.product import Product
from app.schemas.product import (
    ProductCreateRequest,
    ProductDetailResponse,
    ProductResponse,
    ProductUpdateRequest,
    RotateTokenResponse,
)
from app.utils.security import (
    decrypt_integration_token,
    encrypt_integration_token,
    generate_integration_token,
    hash_integration_token,
    token_prefix,
)


def build_widget_snippet(base_url: str, integration_token: str) -> str:
    """Return copy-pasteable HTML script snippet for customer websites."""
    clean_base = base_url.rstrip("/")
    return (
        f'<script src="{clean_base}/widget.js" '
        f'data-product-token="{integration_token}" '
        f'data-position="bottom-right" defer></script>'
    )


def build_mobile_api_example(base_url: str, integration_token: str) -> str:
    """Return documented REST API cURL example for mobile and desktop apps."""
    clean_base = base_url.rstrip("/")
    return (
        f'curl -X POST "{clean_base}/api/ingest/app" \\\n'
        f'  -H "Content-Type: application/json" \\\n'
        f'  -H "X-Product-Token: {integration_token}" \\\n'
        f'  -d \'{{\n'
        f'    "platform": "mobile_api",\n'
        f'    "content": "App freezes briefly when switching tabs on iOS 18.",\n'
        f'    "external_id": "ios-feedback-uuid-001",\n'
        f'    "author_name": "Mobile User"\n'
        f'  }}\''
    )


def get_owned_product(db: Session, product_id: int, owner_id: int) -> Product:
    """Fetch a product and enforce strict ownership isolation."""
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.owner_id == owner_id)
    )
    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )
    return product


def get_product_by_token(db: Session, raw_token: str) -> Optional[Product]:
    """Resolve a product securely by hashing its integration token."""
    if not raw_token or not raw_token.strip():
        return None
    token_hash = hash_integration_token(raw_token)
    return db.scalar(select(Product).where(Product.integration_token_hash == token_hash))


def list_owner_products(db: Session, owner_id: int) -> List[ProductResponse]:
    """List all products owned by the authenticated user with feedback counts."""
    counts_subquery = (
        select(Feedback.product_id, func.count(Feedback.id).label("fb_count"))
        .group_by(Feedback.product_id)
        .subquery()
    )
    rows = db.execute(
        select(Product, func.coalesce(counts_subquery.c.fb_count, 0))
        .outerjoin(counts_subquery, Product.id == counts_subquery.c.product_id)
        .where(Product.owner_id == owner_id)
        .order_by(Product.created_at.desc())
    ).all()

    return [
        ProductResponse(
            id=product.id,
            owner_id=product.owner_id,
            name=product.name,
            description=product.description,
            product_type=product.product_type,
            product_url=product.product_url,
            keywords=list(product.keywords or []),
            integration_token_prefix=product.integration_token_prefix,
            feedback_count=int(fb_count),
            created_at=product.created_at,
            updated_at=product.updated_at,
        )
        for product, fb_count in rows
    ]


def create_product(
    db: Session,
    owner_id: int,
    payload: ProductCreateRequest,
    settings: Settings,
) -> Product:
    """Create a new product with a fresh cryptographically secure integration token."""
    raw_token = generate_integration_token()
    keywords = payload.keywords if payload.keywords else [payload.name]

    product = Product(
        owner_id=owner_id,
        name=payload.name,
        description=payload.description,
        product_type=payload.product_type,
        product_url=payload.product_url,
        keywords=keywords,
        integration_token_hash=hash_integration_token(raw_token),
        integration_token_encrypted=encrypt_integration_token(raw_token, settings.jwt_secret_key),
        integration_token_prefix=token_prefix(raw_token),
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


def update_product(
    db: Session,
    product: Product,
    payload: ProductUpdateRequest,
) -> Product:
    """Update editable fields of an owned product."""
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(product, field, value)
    if not product.keywords:
        product.keywords = [product.name]
    db.commit()
    db.refresh(product)
    return product


def delete_product(db: Session, product: Product) -> None:
    """Delete an owned product and cascade-delete its feedback and analyses."""
    db.delete(product)
    db.commit()


def rotate_product_token(
    db: Session,
    product: Product,
    settings: Settings,
    base_url: str,
) -> RotateTokenResponse:
    """Invalidate the previous integration token and issue a fresh one."""
    new_token = generate_integration_token()
    product.integration_token_hash = hash_integration_token(new_token)
    product.integration_token_encrypted = encrypt_integration_token(
        new_token,
        settings.jwt_secret_key,
    )
    product.integration_token_prefix = token_prefix(new_token)
    db.commit()
    db.refresh(product)
    return RotateTokenResponse(
        integration_token=new_token,
        integration_token_prefix=product.integration_token_prefix,
        widget_snippet=build_widget_snippet(base_url, new_token),
        mobile_api_example=build_mobile_api_example(base_url, new_token),
    )


def get_product_detail(
    db: Session,
    product: Product,
    settings: Settings,
    base_url: str,
) -> ProductDetailResponse:
    """Assemble full product details, analytics breakdowns, snippets, summary, and recent feedback."""
    from app.services.feedback_service import serialize_feedback_item, serialize_product_summary

    decrypted_token = decrypt_integration_token(
        product.integration_token_encrypted,
        settings.jwt_secret_key,
    )
    token_display = decrypted_token or "<regenerate-token-required>"

    total_feedback = int(
        db.scalar(select(func.count(Feedback.id)).where(Feedback.product_id == product.id)) or 0
    )

    sentiment_counts: Dict[str, int] = {"Positive": 0, "Negative": 0, "Neutral": 0}
    sentiment_rows = db.execute(
        select(FeedbackAnalysis.sentiment, func.count(FeedbackAnalysis.id))
        .join(Feedback, Feedback.id == FeedbackAnalysis.feedback_id)
        .where(Feedback.product_id == product.id)
        .group_by(FeedbackAnalysis.sentiment)
    ).all()
    for sentiment, count in sentiment_rows:
        sentiment_counts[sentiment] = int(count)

    category_counts: Dict[str, int] = {
        "Bug Report": 0,
        "Feature Request": 0,
        "General Feedback": 0,
    }
    category_rows = db.execute(
        select(FeedbackAnalysis.category, func.count(FeedbackAnalysis.id))
        .join(Feedback, Feedback.id == FeedbackAnalysis.feedback_id)
        .where(Feedback.product_id == product.id)
        .group_by(FeedbackAnalysis.category)
    ).all()
    for category, count in category_rows:
        category_counts[category] = int(count)

    source_counts: Dict[str, int] = {}
    source_rows = db.execute(
        select(Feedback.source, func.count(Feedback.id))
        .where(Feedback.product_id == product.id)
        .group_by(Feedback.source)
    ).all()
    for source, count in source_rows:
        source_counts[source] = int(count)

    recent_items = db.scalars(
        select(Feedback)
        .options(joinedload(Feedback.analysis), joinedload(Feedback.product))
        .where(Feedback.product_id == product.id)
        .order_by(Feedback.collected_at.desc(), Feedback.id.desc())
        .limit(10)
    ).all()

    summary_model = product.summary

    return ProductDetailResponse(
        id=product.id,
        owner_id=product.owner_id,
        name=product.name,
        description=product.description,
        product_type=product.product_type,
        product_url=product.product_url,
        keywords=list(product.keywords or []),
        integration_token_prefix=product.integration_token_prefix,
        feedback_count=total_feedback,
        created_at=product.created_at,
        updated_at=product.updated_at,
        integration_token=decrypted_token,
        widget_snippet=build_widget_snippet(base_url, token_display),
        mobile_api_example=build_mobile_api_example(base_url, token_display),
        sentiment_counts=sentiment_counts,
        category_counts=category_counts,
        source_counts=source_counts,
        summary=serialize_product_summary(product.id, summary_model),
        recent_feedback=[serialize_feedback_item(item) for item in recent_items],
    )

