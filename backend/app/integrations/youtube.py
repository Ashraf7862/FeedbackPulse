"""Official YouTube Data API v3 integration for public video comment collection."""

import logging
import re
from typing import List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

import httpx

from app.config import Settings
from app.integrations.base import (
    BasePlatformIntegration,
    CollectionResult,
    NormalizedFeedback,
)

logger = logging.getLogger(__name__)

YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"


def extract_youtube_video_id(url: Optional[str]) -> Optional[str]:
    """Extract a YouTube video ID if product_url points directly to a YouTube video."""
    if not url:
        return None
    parsed = urlparse(url)
    host = (parsed.netloc or "").lower()
    if "youtu.be" in host:
        video_id = parsed.path.strip("/").split("/")[0]
        return video_id if re.match(r"^[A-Za-z0-9_-]{11}$", video_id) else None
    if "youtube.com" in host:
        qs = parse_qs(parsed.query)
        candidate = (qs.get("v") or [None])[0]
        if candidate and re.match(r"^[A-Za-z0-9_-]{11}$", candidate):
            return candidate
    return None


class YouTubeIntegration(BasePlatformIntegration):
    """Collects public video comments via the official YouTube Data API v3."""

    platform_name = "youtube"
    display_name = "YouTube"

    def __init__(
        self,
        settings: Settings,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self._api_key = settings.youtube_api_key
        self._transport = transport

    def check_configuration(self) -> Tuple[str, str]:
        if not self._api_key:
            return (
                "unconfigured",
                "Missing YOUTUBE_API_KEY on the backend. Configure a YouTube Data API v3 key "
                "in Google Cloud Console (standard projects allow 10,000 daily units and 100 search calls/day).",
            )
        return (
            "configured",
            "YouTube Data API v3 key configured on backend (respecting daily quota and commentThreads limits).",
        )

    async def collect_for_product(
        self,
        *,
        product_name: str,
        keywords: List[str],
        product_url: Optional[str] = None,
    ) -> CollectionResult:
        config_status, config_detail = self.check_configuration()
        if config_status != "configured":
            return CollectionResult(
                platform_name=self.platform_name,
                status="unconfigured",
                message=config_detail,
                error_message=config_detail,
            )

        headers = {"X-Goog-Api-Key": self._api_key or ""}
        video_ids: List[str] = []
        direct_video_id = extract_youtube_video_id(product_url)
        if direct_video_id:
            video_ids.append(direct_video_id)

        terms = self.build_search_terms(product_name, keywords)
        if not video_ids and not terms:
            return CollectionResult(
                platform_name=self.platform_name,
                status="success",
                message="No YouTube video URL or search keywords configured.",
                items=[],
            )

        try:
            async with httpx.AsyncClient(timeout=20.0, transport=self._transport) as client:
                if not video_ids:
                    query = " ".join(terms[:3])
                    search_resp = await client.get(
                        f"{YOUTUBE_API_BASE}/search",
                        headers=headers,
                        params={
                            "part": "snippet",
                            "type": "video",
                            "q": query,
                            "maxResults": 3,
                            "order": "date",
                        },
                    )
                    error_result = self._handle_error_response(search_resp)
                    if error_result is not None:
                        return error_result

                    search_data = search_resp.json()
                    for item in search_data.get("items") or []:
                        vid = (item.get("id") or {}).get("videoId")
                        if vid:
                            video_ids.append(vid)

                items: List[NormalizedFeedback] = []
                for video_id in video_ids:
                    comments_resp = await client.get(
                        f"{YOUTUBE_API_BASE}/commentThreads",
                        headers=headers,
                        params={
                            "part": "snippet",
                            "videoId": video_id,
                            "maxResults": 20,
                            "order": "time",
                            "textFormat": "plainText",
                        },
                    )
                    if comments_resp.status_code == 403 and _is_comments_disabled(comments_resp):
                        continue

                    error_result = self._handle_error_response(comments_resp)
                    if error_result is not None:
                        return error_result

                    thread_data = comments_resp.json()
                    for thread in thread_data.get("items") or []:
                        top_comment = (
                            (thread.get("snippet") or {}).get("topLevelComment") or {}
                        )
                        snippet = top_comment.get("snippet") or {}
                        text = (snippet.get("textDisplay") or "").strip()
                        if len(text) < 4:
                            continue

                        comment_id = thread.get("id") or top_comment.get("id")
                        items.append(
                            NormalizedFeedback(
                                source=self.platform_name,
                                external_id=str(comment_id) if comment_id else None,
                                content=text[:4000],
                                source_url=(
                                    f"https://www.youtube.com/watch?v={video_id}&lc={comment_id}"
                                    if comment_id
                                    else f"https://www.youtube.com/watch?v={video_id}"
                                ),
                                author_name=snippet.get("authorDisplayName"),
                                author_handle=None,
                                original_created_at=self.parse_iso_timestamp(
                                    snippet.get("publishedAt")
                                ),
                            )
                        )
        except httpx.TimeoutException:
            msg = "YouTube Data API request timed out."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )
        except httpx.RequestError as exc:
            logger.warning("YouTube network error: %s", exc.__class__.__name__)
            msg = "Network error communicating with YouTube Data API v3."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )
        except ValueError:
            msg = "YouTube Data API returned invalid JSON."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )

        return CollectionResult(
            platform_name=self.platform_name,
            status="success",
            message=f"Collected {len(items)} comment(s) from {len(video_ids)} YouTube video(s).",
            items=items,
        )

    def _handle_error_response(self, response: httpx.Response) -> Optional[CollectionResult]:
        if response.status_code < 400:
            return None

        reason = ""
        message = f"YouTube API error ({response.status_code})"
        try:
            err = (response.json().get("error") or {})
            message = str(err.get("message") or message)
            errors = err.get("errors") or []
            if errors and isinstance(errors[0], dict):
                reason = str(errors[0].get("reason") or "")
        except ValueError:
            pass

        if response.status_code == 429 or reason in {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
            return CollectionResult(
                platform_name=self.platform_name,
                status="rate_limited",
                message=f"YouTube Data API quota exceeded: {message}",
                error_message=message,
            )
        if response.status_code in (401, 403):
            return CollectionResult(
                platform_name=self.platform_name,
                status="restricted",
                message=f"YouTube Data API access restricted: {message}",
                error_message=message,
            )
        return CollectionResult(
            platform_name=self.platform_name,
            status="error",
            message=message,
            error_message=message,
        )


def _is_comments_disabled(response: httpx.Response) -> bool:
    try:
        errors = (response.json().get("error") or {}).get("errors") or []
        return any(e.get("reason") == "commentsDisabled" for e in errors if isinstance(e, dict))
    except ValueError:
        return False

