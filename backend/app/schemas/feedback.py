"""Pydantic schemas for feedback ingestion, AI analysis, and filtering responses."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

SentimentLiteral = Literal["Positive", "Negative", "Neutral"]
CategoryLiteral = Literal["Bug Report", "Feature Request", "General Feedback"]
FeedbackSourceLiteral = Literal[
    "website_widget",
    "mobile_api",
    "desktop_api",
    "reddit",
    "youtube",
    "instagram",
    "facebook",
]


class WidgetFeedbackRequest(BaseModel):
    """Public payload sent by the embeddable website feedback widget."""

    content: str = Field(..., min_length=3, max_length=2500)
    author_name: Optional[str] = Field(default=None, max_length=100)
    page_url: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("content")
    @classmethod
    def _clean_content(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Feedback content must be at least 3 characters long.")
        return cleaned

    @field_validator("author_name", "page_url", mode="before")
    @classmethod
    def _empty_to_none(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class AppFeedbackIngestRequest(BaseModel):
    """Documented REST API payload for mobile and desktop applications."""

    content: str = Field(..., min_length=3, max_length=4000)
    platform: Literal["mobile_api", "desktop_api"] = "mobile_api"
    external_id: Optional[str] = Field(default=None, max_length=255)
    author_name: Optional[str] = Field(default=None, max_length=150)
    source_url: Optional[str] = Field(default=None, max_length=1000)
    original_created_at: Optional[datetime] = None

    @field_validator("content")
    @classmethod
    def _clean_content(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Feedback content must be at least 3 characters long.")
        return cleaned

    @field_validator("external_id", "author_name", "source_url", mode="before")
    @classmethod
    def _empty_to_none(cls, value: Optional[str]) -> Optional[str]:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class FeedbackIngestResponse(BaseModel):
    """Response returned after receiving direct widget or mobile/desktop feedback."""

    id: int
    product_id: int
    source: str
    analysis_status: str
    duplicate: bool = False
    message: str


class FeedbackAnalysisResponse(BaseModel):
    """Structured AI analysis attached to a feedback item."""

    id: int
    sentiment: SentimentLiteral
    category: CategoryLiteral
    summary: str
    analyzed_at: datetime
    model_name: str

    model_config = {"from_attributes": True}


class FeedbackItemResponse(BaseModel):
    """Feedback item representation returned on product, dashboard, and feedback pages."""

    id: int
    product_id: int
    product_name: str
    source: str
    external_id: Optional[str]
    content: str
    source_url: Optional[str]
    author_name: Optional[str]
    author_handle: Optional[str]
    original_created_at: Optional[datetime]
    collected_at: datetime
    analysis_status: str
    analysis_error: Optional[str]
    analysis_attempts: int
    analysis: Optional[FeedbackAnalysisResponse] = None


class FeedbackListResponse(BaseModel):
    """Paginated unified feedback list."""

    items: List[FeedbackItemResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ProductSummaryResponse(BaseModel):
    """Cached product-level AI summary stored in PostgreSQL."""

    product_id: int
    overall_sentiment: Optional[str] = None
    summary_text: str
    common_complaints: List[str] = Field(default_factory=list)
    requested_features: List[str] = Field(default_factory=list)
    repeated_issues: List[str] = Field(default_factory=list)
    positive_highlights: List[str] = Field(default_factory=list)
    important_trends: List[str] = Field(default_factory=list)
    feedback_count_snapshot: int = 0
    status: str
    error_message: Optional[str] = None
    model_name: Optional[str] = None
    generated_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class GeminiFeedbackAnalysisOutput(BaseModel):
    """Strict validation schema for Gemini per-feedback structured output."""

    sentiment: SentimentLiteral
    category: CategoryLiteral
    summary: str = Field(..., min_length=3, max_length=400)


class GeminiProductSummaryOutput(BaseModel):
    """Strict validation schema for Gemini product-level structured summary output."""

    overall_sentiment: SentimentLiteral
    summary_text: str = Field(..., min_length=10, max_length=2500)
    common_complaints: List[str] = Field(default_factory=list, max_length=8)
    requested_features: List[str] = Field(default_factory=list, max_length=8)
    repeated_issues: List[str] = Field(default_factory=list, max_length=8)
    positive_highlights: List[str] = Field(default_factory=list, max_length=8)
    important_trends: List[str] = Field(default_factory=list, max_length=8)

