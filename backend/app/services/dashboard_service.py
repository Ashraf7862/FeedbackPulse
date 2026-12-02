"""Dashboard aggregation service built strictly from stored PostgreSQL data."""

from typing import Dict, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.feedback import Feedback
from app.models.feedback_analysis import FeedbackAnalysis
from app.models.product import Product
from app.models.product_summary import ProductSummary
from app.schemas.dashboard import DashboardProductOverview, DashboardStatsResponse
from app.services.feedback_service import serialize_feedback_item


def get_dashboard_stats(db: Session, owner_id: int) -> DashboardStatsResponse:
    """Compute real-time dashboard statistics from stored products, feedback, and analyses."""
    products = db.scalars(
        select(Product)
        .options(joinedload(Product.summary))
        .where(Product.owner_id == owner_id)
        .order_by(Product.created_at.desc())
    ).all()

    total_products = len(products)
    total_feedback = int(
        db.scalar(
            select(func.count(Feedback.id))
            .join(Product, Product.id == Feedback.product_id)
            .where(Product.owner_id == owner_id)
        )
        or 0
    )

    sentiment_counts: Dict[str, int] = {"Positive": 0, "Negative": 0, "Neutral": 0}
    sentiment_rows = db.execute(
        select(FeedbackAnalysis.sentiment, func.count(FeedbackAnalysis.id))
        .join(Feedback, Feedback.id == FeedbackAnalysis.feedback_id)
        .join(Product, Product.id == Feedback.product_id)
        .where(Product.owner_id == owner_id)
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
        .join(Product, Product.id == Feedback.product_id)
        .where(Product.owner_id == owner_id)
        .group_by(FeedbackAnalysis.category)
    ).all()
    for category, count in category_rows:
        category_counts[category] = int(count)

    source_counts: Dict[str, int] = {}
    source_rows = db.execute(
        select(Feedback.source, func.count(Feedback.id))
        .join(Product, Product.id == Feedback.product_id)
        .where(Product.owner_id == owner_id)
        .group_by(Feedback.source)
    ).all()
    for source, count in source_rows:
        source_counts[source] = int(count)

    status_rows = db.execute(
        select(Feedback.analysis_status, func.count(Feedback.id))
        .join(Product, Product.id == Feedback.product_id)
        .where(Product.owner_id == owner_id)
        .group_by(Feedback.analysis_status)
    ).all()
    status_map = {status_name: int(count) for status_name, count in status_rows}
    pending_count = status_map.get("pending", 0) + status_map.get("processing", 0)
    failed_count = status_map.get("failed", 0)

    # Per-product sentiment breakdown for dashboard overview cards
    per_product_totals = dict(
        db.execute(
            select(Feedback.product_id, func.count(Feedback.id))
            .join(Product, Product.id == Feedback.product_id)
            .where(Product.owner_id == owner_id)
            .group_by(Feedback.product_id)
        ).all()
    )
    per_product_sentiments: Dict[int, Dict[str, int]] = {}
    per_prod_rows = db.execute(
        select(Feedback.product_id, FeedbackAnalysis.sentiment, func.count(FeedbackAnalysis.id))
        .join(Feedback, Feedback.id == FeedbackAnalysis.feedback_id)
        .join(Product, Product.id == Feedback.product_id)
        .where(Product.owner_id == owner_id)
        .group_by(Feedback.product_id, FeedbackAnalysis.sentiment)
    ).all()
    for pid, sent, cnt in per_prod_rows:
        per_product_sentiments.setdefault(pid, {})[sent] = int(cnt)

    product_overviews: List[DashboardProductOverview] = []
    for prod in products:
        sent_map = per_product_sentiments.get(prod.id, {})
        summary: ProductSummary | None = prod.summary
        product_overviews.append(
            DashboardProductOverview(
                id=prod.id,
                name=prod.name,
                product_type=prod.product_type,
                total_feedback=int(per_product_totals.get(prod.id, 0)),
                positive_count=sent_map.get("Positive", 0),
                negative_count=sent_map.get("Negative", 0),
                neutral_count=sent_map.get("Neutral", 0),
                overall_sentiment=summary.overall_sentiment if summary else None,
                summary_text=summary.summary_text if summary else None,
            )
        )

    recent_items = db.scalars(
        select(Feedback)
        .join(Product, Product.id == Feedback.product_id)
        .options(joinedload(Feedback.analysis), joinedload(Feedback.product))
        .where(Product.owner_id == owner_id)
        .order_by(Feedback.collected_at.desc(), Feedback.id.desc())
        .limit(8)
    ).all()

    overall_summary_text = _compose_overall_summary(
        total_products=total_products,
        total_feedback=total_feedback,
        sentiment_counts=sentiment_counts,
        category_counts=category_counts,
        pending_count=pending_count,
        failed_count=failed_count,
    )

    return DashboardStatsResponse(
        total_products=total_products,
        total_feedback=total_feedback,
        positive_count=sentiment_counts["Positive"],
        negative_count=sentiment_counts["Negative"],
        neutral_count=sentiment_counts["Neutral"],
        pending_analysis_count=pending_count,
        failed_analysis_count=failed_count,
        category_counts=category_counts,
        source_counts=source_counts,
        overall_summary_text=overall_summary_text,
        product_overviews=product_overviews,
        recent_feedback=[serialize_feedback_item(item) for item in recent_items],
    )


def _compose_overall_summary(
    *,
    total_products: int,
    total_feedback: int,
    sentiment_counts: Dict[str, int],
    category_counts: Dict[str, int],
    pending_count: int,
    failed_count: int,
) -> str:
    """Build an honest, non-AI-blocking overall portfolio summary from PostgreSQL counts."""
    if total_products == 0:
        return "You have not registered any products yet. Add a product in My Products to start collecting feedback."
    if total_feedback == 0:
        return (
            f"You have {total_products} registered product(s), with no feedback collected yet. "
            "Install your website widget, send feedback via the mobile/desktop API, or collect from configured external platforms."
        )

    analyzed_total = sum(sentiment_counts.values())
    if analyzed_total == 0:
        return (
            f"{total_feedback} feedback item(s) collected across {total_products} product(s). "
            f"{pending_count} item(s) pending AI analysis and {failed_count} failed."
        )

    pos = sentiment_counts["Positive"]
    neg = sentiment_counts["Negative"]
    neu = sentiment_counts["Neutral"]
    dominant = max(sentiment_counts, key=lambda key: sentiment_counts[key])

    top_category = max(category_counts, key=lambda key: category_counts[key])
    summary = (
        f"Across {total_products} product(s), {analyzed_total} of {total_feedback} feedback item(s) "
        f"have been analyzed ({pos} Positive, {neg} Negative, {neu} Neutral). "
        f"Overall sentiment leans {dominant}, with '{top_category}' as the most frequent category "
        f"({category_counts[top_category]} items)."
    )
    if pending_count or failed_count:
        summary += f" ({pending_count} pending, {failed_count} failed analysis)."
    return summary

