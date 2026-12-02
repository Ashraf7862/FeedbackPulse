"""Feedback AI analysis ORM model."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.feedback import Feedback


class FeedbackAnalysis(Base):
    """Gemini AI structured analysis for a single feedback item."""

    __tablename__ = "feedback_analysis"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    feedback_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("feedback.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    sentiment: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)

    feedback: Mapped["Feedback"] = relationship("Feedback", back_populates="analysis")

