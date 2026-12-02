"""Pydantic schemas for dashboard statistics and insights."""

from typing import Dict, List, Optional

from pydantic import BaseModel

from app.schemas.feedback import FeedbackItemResponse


class DashboardProductOverview(BaseModel):
    """Concise per-product snapshot shown on the owner dashboard."""

    id: int
    name: str
    product_type: str
    total_feedback: int
    positive_count: int
    negative_count: int
    neutral_count: int
    overall_sentiment: Optional[str] = None
    summary_text: Optional[str] = None


class DashboardStatsResponse(BaseModel):
    """Aggregated owner dashboard metrics built strictly from stored PostgreSQL data."""

    total_products: int
    total_feedback: int
    positive_count: int
    negative_count: int
    neutral_count: int
    pending_analysis_count: int
    failed_analysis_count: int
    category_counts: Dict[str, int]
    source_counts: Dict[str, int]
    overall_summary_text: str
    product_overviews: List[DashboardProductOverview]
    recent_feedback: List[FeedbackItemResponse]

