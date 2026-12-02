"""Service coordinating external feedback collection, deduplication, status tracking, and logs."""

from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, sessionmaker

from app.ai.gemini_service import GeminiService
from app.config import Settings
from app.integrations import build_platform_integrations
from app.integrations.base import BasePlatformIntegration, CollectionResult
from app.models.integration import CollectionLog, PlatformIntegration
from app.models.product import Product
from app.schemas.monitoring import (
    CollectionLogResponse,
    MonitoringOverviewResponse,
    PlatformCollectionOutcome,
    PlatformStatusResponse,
)
from app.services.analysis_service import analyze_feedback_by_id
from app.services.feedback_service import save_feedback_item


def sync_platform_statuses(
    db: Session,
    settings: Settings,
    integrations: Optional[List[BasePlatformIntegration]] = None,
) -> List[PlatformIntegration]:
    """Ensure all 4 platform_integrations rows exist and reflect current backend config."""
    adapters = integrations if integrations is not None else build_platform_integrations(settings)
    now = datetime.now(timezone.utc)
    records: List[PlatformIntegration] = []

    for adapter in adapters:
        config_status, detail = adapter.check_configuration()
        record = db.scalar(
            select(PlatformIntegration).where(
                PlatformIntegration.platform_name == adapter.platform_name
            )
        )
        if record is None:
            record = PlatformIntegration(
                platform_name=adapter.platform_name,
                status=config_status,
                status_detail=detail,
                last_checked_at=now,
                error_message=detail if config_status != "configured" else None,
            )
            db.add(record)
        else:
            record.status_detail = detail
            # Update status when unconfigured or newly configured unless a runtime restriction/rate_limit was observed
            if config_status == "unconfigured":
                record.status = "unconfigured"
                record.error_message = detail
            elif record.status == "unconfigured" and config_status == "configured":
                record.status = "configured"
                record.error_message = None
            record.last_checked_at = now
        records.append(record)

    db.commit()
    return records


def get_monitoring_overview(
    db: Session,
    settings: Settings,
    owner_id: int,
) -> MonitoringOverviewResponse:
    """Return informational platform statuses and recent collection logs for the owner's products."""
    adapters = build_platform_integrations(settings)
    display_names = {a.platform_name: a.display_name for a in adapters}
    records = sync_platform_statuses(db, settings, adapters)

    platforms = [
        PlatformStatusResponse(
            platform_name=rec.platform_name,
            display_name=display_names.get(rec.platform_name, rec.platform_name.title()),
            status=rec.status,
            status_detail=rec.status_detail,
            last_checked_at=rec.last_checked_at,
            last_successful_collection=rec.last_successful_collection,
            error_message=rec.error_message,
            total_collected=rec.total_collected,
        )
        for rec in records
    ]

    logs = db.scalars(
        select(CollectionLog)
        .outerjoin(Product, Product.id == CollectionLog.product_id)
        .options(joinedload(CollectionLog.product))
        .where((CollectionLog.product_id.is_(None)) | (Product.owner_id == owner_id))
        .order_by(CollectionLog.started_at.desc(), CollectionLog.id.desc())
        .limit(30)
    ).all()

    log_items = [
        CollectionLogResponse(
            id=log.id,
            platform_name=log.platform_name,
            product_id=log.product_id,
            product_name=log.product.name if log.product else None,
            status=log.status,
            collected_count=log.collected_count,
            skipped_duplicates=log.skipped_duplicates,
            error_message=log.error_message,
            started_at=log.started_at,
            completed_at=log.completed_at,
        )
        for log in logs
    ]
    return MonitoringOverviewResponse(platforms=platforms, recent_logs=log_items)


async def collect_external_feedback_for_product(
    session_factory: sessionmaker,
    product_id: int,
    settings: Settings,
    *,
    integrations: Optional[List[BasePlatformIntegration]] = None,
    gemini: Optional[GeminiService] = None,
    run_analysis: bool = True,
) -> List[PlatformCollectionOutcome]:
    """Run all external platform integrations for a single product independently."""
    adapters = integrations if integrations is not None else build_platform_integrations(settings)

    with session_factory() as db:
        product = db.scalar(select(Product).where(Product.id == product_id))
        if product is None:
            return []
        product_name = product.name
        keywords = list(product.keywords or [])
        product_url = product.product_url
        sync_platform_statuses(db, settings, adapters)

    outcomes: List[PlatformCollectionOutcome] = []
    new_feedback_ids: List[int] = []

    for adapter in adapters:
        started_at = datetime.now(timezone.utc)
        result: CollectionResult = await adapter.collect_for_product(
            product_name=product_name,
            keywords=keywords,
            product_url=product_url,
        )
        completed_at = datetime.now(timezone.utc)

        collected_count = 0
        skipped_duplicates = 0

        with session_factory() as db:
            if result.status == "success":
                for item in result.items:
                    record, is_new = save_feedback_item(
                        db,
                        product_id=product_id,
                        source=item.source,
                        content=item.content,
                        external_id=item.external_id,
                        source_url=item.source_url,
                        author_name=item.author_name,
                        author_handle=item.author_handle,
                        original_created_at=item.original_created_at,
                    )
                    if is_new:
                        collected_count += 1
                        new_feedback_ids.append(record.id)
                    else:
                        skipped_duplicates += 1

            # Record collection audit log
            log_entry = CollectionLog(
                platform_name=adapter.platform_name,
                product_id=product_id,
                status=result.status,
                collected_count=collected_count,
                skipped_duplicates=skipped_duplicates,
                error_message=result.error_message,
                started_at=started_at,
                completed_at=completed_at,
            )
            db.add(log_entry)

            # Update platform_integrations health record
            platform_row = db.scalar(
                select(PlatformIntegration).where(
                    PlatformIntegration.platform_name == adapter.platform_name
                )
            )
            if platform_row is not None:
                platform_row.last_checked_at = completed_at
                if result.status == "success":
                    platform_row.status = "configured"
                    platform_row.last_successful_collection = completed_at
                    platform_row.error_message = None
                    platform_row.total_collected += collected_count
                else:
                    platform_row.status = result.status
                    platform_row.error_message = result.error_message or result.message

            db.commit()

        outcomes.append(
            PlatformCollectionOutcome(
                platform_name=adapter.platform_name,
                status=result.status,
                collected_count=collected_count,
                skipped_duplicates=skipped_duplicates,
                message=result.message,
                error_message=result.error_message,
            )
        )

    if run_analysis and new_feedback_ids and gemini is not None and gemini.is_configured():
        for feedback_id in new_feedback_ids:
            fb = await analyze_feedback_by_id(session_factory, feedback_id, gemini)
            if fb is not None and fb.analysis_error and "quota" in fb.analysis_error.lower():
                break

    return outcomes

