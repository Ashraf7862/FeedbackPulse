"""Product-level AI summary ORM model."""

from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.product import Product


class ProductSummary(Base):
    """Stored product-level AI insights generated from collected feedback."""

    __tablename__ = "product_summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    product_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("products.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    overall_sentiment: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    common_complaints: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    requested_features: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    repeated_issues: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    positive_highlights: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    important_trends: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)

    feedback_count_snapshot: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="insufficient_data")
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    generated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    product: Mapped["Product"] = relationship("Product", back_populates="summary")

