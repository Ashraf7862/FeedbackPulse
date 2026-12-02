"""Product ORM model."""

from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.feedback import Feedback
    from app.models.integration import CollectionLog
    from app.models.product_summary import ProductSummary
    from app.models.user import User


class Product(Base):
    """Product registered by a product owner for feedback monitoring."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    product_type: Mapped[str] = mapped_column(String(40), nullable=False)
    product_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    keywords: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)

    # Secure integration token storage:
    # - hash is indexed for constant/fast lookup during ingestion without storing raw secrets
    # - encrypted token lets the authenticated owner copy widget/API snippets without re-creating
    # - prefix provides a safe partial display value for logs/UI
    integration_token_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
    )
    integration_token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    integration_token_prefix: Mapped[str] = mapped_column(String(20), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    owner: Mapped["User"] = relationship("User", back_populates="products")
    feedback_items: Mapped[List["Feedback"]] = relationship(
        "Feedback",
        back_populates="product",
        cascade="all, delete-orphan",
    )
    summary: Mapped[Optional["ProductSummary"]] = relationship(
        "ProductSummary",
        back_populates="product",
        uselist=False,
        cascade="all, delete-orphan",
    )
    collection_logs: Mapped[List["CollectionLog"]] = relationship(
        "CollectionLog",
        back_populates="product",
        cascade="all, delete-orphan",
    )

