"""Shared base contracts and normalization helpers for external platform integrations."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional, Tuple


@dataclass
class NormalizedFeedback:
    """Common feedback record produced by every external platform integration."""

    source: str
    external_id: Optional[str]
    content: str
    source_url: Optional[str] = None
    author_name: Optional[str] = None
    author_handle: Optional[str] = None
    original_created_at: Optional[datetime] = None


@dataclass
class CollectionResult:
    """Outcome of probing or collecting feedback from an external platform."""

    platform_name: str
    status: str  # "success", "unconfigured", "restricted", "rate_limited", "error"
    message: str
    items: List[NormalizedFeedback] = field(default_factory=list)
    error_message: Optional[str] = None


class BasePlatformIntegration(ABC):
    """Abstract base class implemented by each official external platform module."""

    platform_name: str
    display_name: str

    @abstractmethod
    def check_configuration(self) -> Tuple[str, str]:
        """Inspect backend configuration without assuming unrestricted access.

        Returns (status, status_detail) where status is one of:
        'configured', 'unconfigured', 'restricted'.
        """

    @abstractmethod
    async def collect_for_product(
        self,
        *,
        product_name: str,
        keywords: List[str],
        product_url: Optional[str] = None,
    ) -> CollectionResult:
        """Collect permitted public feedback for a product using official APIs."""

    @staticmethod
    def build_search_terms(product_name: str, keywords: List[str]) -> List[str]:
        """Construct clean deduplicated search terms from product name and keywords."""
        terms: List[str] = []
        seen = set()
        for raw in [product_name, *keywords]:
            cleaned = (raw or "").strip()
            if not cleaned:
                continue
            low = cleaned.lower()
            if low not in seen:
                seen.add(low)
                terms.append(cleaned)
        return terms[:6]

    @staticmethod
    def text_matches_terms(text: str, terms: List[str]) -> bool:
        """Case-insensitive check whether feedback text references any search term."""
        lowered = text.lower()
        return any(term.lower() in lowered for term in terms if term)

    @staticmethod
    def parse_iso_timestamp(value: Optional[str]) -> Optional[datetime]:
        """Parse an ISO-8601 timestamp string safely into UTC datetime."""
        if not value:
            return None
        try:
            normalized = value.replace("Z", "+00:00")
            parsed = datetime.fromisoformat(normalized)
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            return None

    @staticmethod
    def parse_unix_timestamp(value: Optional[float | int]) -> Optional[datetime]:
        """Convert a numeric UTC epoch timestamp safely into datetime."""
        if value is None:
            return None
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (TypeError, ValueError, OSError):
            return None

