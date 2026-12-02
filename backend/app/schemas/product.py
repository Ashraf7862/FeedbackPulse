"""Pydantic schemas for product CRUD, token rotation, and detail pages."""

from datetime import datetime
from typing import Dict, List, Literal, Optional, Union
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from app.schemas.feedback import FeedbackItemResponse, ProductSummaryResponse

ProductTypeLiteral = Literal[
    "Website",
    "Android application",
    "iOS application",
    "Desktop application",
]


def _normalize_keywords(raw: Union[List[str], str, None]) -> List[str]:
    if raw is None:
        return []
    parts = raw.split(",") if isinstance(raw, str) else raw
    seen = set()
    cleaned: List[str] = []
    for item in parts:
        kw = str(item).strip()
        if not kw:
            continue
        if len(kw) > 60:
            raise ValueError("Each keyword must be 60 characters or fewer.")
        lowered = kw.lower()
        if lowered not in seen:
            seen.add(lowered)
            cleaned.append(kw)
    if len(cleaned) > 20:
        raise ValueError("At most 20 keywords may be specified per product.")
    return cleaned


def _validate_optional_url(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Product URL must start with http:// or https:// and include a valid host.")
    if len(cleaned) > 500:
        raise ValueError("Product URL must be 500 characters or fewer.")
    return cleaned


class ProductCreateRequest(BaseModel):
    """Payload to register a new product."""

    name: str = Field(..., min_length=2, max_length=150)
    description: str = Field(..., min_length=5, max_length=2000)
    product_type: ProductTypeLiteral
    product_url: Optional[str] = None
    keywords: Union[List[str], str] = Field(default_factory=list)

    @field_validator("name", "description")
    @classmethod
    def _clean_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("product_url", mode="before")
    @classmethod
    def _validate_url(cls, value: Optional[str]) -> Optional[str]:
        return _validate_optional_url(value)

    @field_validator("keywords", mode="before")
    @classmethod
    def _validate_keywords(cls, value: Union[List[str], str, None]) -> List[str]:
        return _normalize_keywords(value)


class ProductUpdateRequest(BaseModel):
    """Payload to update an owned product."""

    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    description: Optional[str] = Field(default=None, min_length=5, max_length=2000)
    product_type: Optional[ProductTypeLiteral] = None
    product_url: Optional[str] = None
    keywords: Optional[Union[List[str], str]] = None

    @field_validator("name", "description")
    @classmethod
    def _clean_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("product_url", mode="before")
    @classmethod
    def _validate_url(cls, value: Optional[str]) -> Optional[str]:
        return _validate_optional_url(value)

    @field_validator("keywords", mode="before")
    @classmethod
    def _validate_keywords(cls, value: Union[List[str], str, None]) -> Optional[List[str]]:
        if value is None:
            return None
        return _normalize_keywords(value)


class ProductResponse(BaseModel):
    """Product list item returned to the product owner."""

    id: int
    owner_id: int
    name: str
    description: str
    product_type: str
    product_url: Optional[str]
    keywords: List[str]
    integration_token_prefix: str
    feedback_count: int = 0
    created_at: datetime
    updated_at: datetime


class ProductDetailResponse(ProductResponse):
    """Full product overview including analytics, snippets, summary, and recent feedback."""

    integration_token: Optional[str] = None
    widget_snippet: str
    mobile_api_example: str
    sentiment_counts: Dict[str, int]
    category_counts: Dict[str, int]
    source_counts: Dict[str, int]
    summary: Optional[ProductSummaryResponse] = None
    recent_feedback: List[FeedbackItemResponse] = Field(default_factory=list)


class RotateTokenResponse(BaseModel):
    """Response returned when the owner rotates a product's integration token."""

    integration_token: str
    integration_token_prefix: str
    widget_snippet: str
    mobile_api_example: str

