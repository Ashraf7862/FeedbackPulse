"""Informational Monitoring Status endpoints for external platform integrations."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models.user import User
from app.schemas.monitoring import MonitoringOverviewResponse
from app.services.auth_service import get_current_user
from app.services.collection_service import get_monitoring_overview

router = APIRouter(prefix="/api/monitoring", tags=["Monitoring Status"])


@router.get("", response_model=MonitoringOverviewResponse)
def monitoring_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MonitoringOverviewResponse:
    """Return availability status and recent collection logs for external integrations."""
    return get_monitoring_overview(db, settings, current_user.id)


@router.post("/refresh", response_model=MonitoringOverviewResponse)
def refresh_monitoring_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MonitoringOverviewResponse:
    """Re-evaluate backend integration configuration status and return updated overview."""
    return get_monitoring_overview(db, settings, current_user.id)

