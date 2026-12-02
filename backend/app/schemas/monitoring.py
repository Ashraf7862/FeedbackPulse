"""Pydantic schemas for external platform monitoring status and collection logs."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel


class PlatformStatusResponse(BaseModel):
    """Informational status for a supported external platform integration."""

    platform_name: str
    display_name: str
    status: str
    status_detail: Optional[str] = None
    last_checked_at: Optional[datetime] = None
    last_successful_collection: Optional[datetime] = None
    error_message: Optional[str] = None
    total_collected: int = 0


class CollectionLogResponse(BaseModel):
    """Single collection execution log record."""

    id: int
    platform_name: str
    product_id: Optional[int] = None
    product_name: Optional[str] = None
    status: str
    collected_count: int
    skipped_duplicates: int
    error_message: Optional[str] = None
    started_at: datetime
    completed_at: Optional[datetime] = None


class MonitoringOverviewResponse(BaseModel):
    """Full Monitoring Status page payload."""

    platforms: List[PlatformStatusResponse]
    recent_logs: List[CollectionLogResponse]


class PlatformCollectionOutcome(BaseModel):
    """Outcome of running external collection for a single platform."""

    platform_name: str
    status: str
    collected_count: int
    skipped_duplicates: int
    message: str
    error_message: Optional[str] = None


class ProductCollectionRunResponse(BaseModel):
    """Result of manually triggering external collection for one product."""

    product_id: int
    outcomes: List[PlatformCollectionOutcome]

