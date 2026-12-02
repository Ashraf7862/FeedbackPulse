"""Official Instagram Graph API integration (Business/Creator account scoped)."""

import logging
from typing import List, Optional, Tuple

import httpx

from app.config import Settings
from app.integrations.base import (
    BasePlatformIntegration,
    CollectionResult,
    NormalizedFeedback,
)

logger = logging.getLogger(__name__)

META_GRAPH_API_BASE = "https://graph.facebook.com/v21.0"


class InstagramIntegration(BasePlatformIntegration):
    """Collects comments from an authorized Instagram Business/Creator account via Graph API.

    Meta prohibits arbitrary global public keyword/comment searches on Instagram.
    Comment reading is strictly scoped to media on a connected Business/Creator
    account (or requires Business Verification + Instagram Public Content Access).
    """

    platform_name = "instagram"
    display_name = "Instagram"

    def __init__(
        self,
        settings: Settings,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self._access_token = settings.instagram_access_token
        self._ig_account_id = settings.instagram_business_account_id
        self._transport = transport

    def check_configuration(self) -> Tuple[str, str]:
        if not self._access_token or not self._ig_account_id:
            return (
                "unconfigured",
                "Missing INSTAGRAM_ACCESS_TOKEN and/or INSTAGRAM_BUSINESS_ACCOUNT_ID. "
                "Instagram Graph API does not allow arbitrary public comment searches; it requires "
                "an Instagram Business/Creator account linked to a Meta app with instagram_basic "
                "and instagram_manage_comments permissions (plus Business Verification for public hashtags).",
            )
        return (
            "configured",
            "Instagram Graph API credentials configured for authorized Business/Creator media comments.",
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

        terms = self.build_search_terms(product_name, keywords)
        headers = {"Authorization": f"Bearer {self._access_token}"}

        try:
            async with httpx.AsyncClient(timeout=20.0, transport=self._transport) as client:
                media_resp = await client.get(
                    f"{META_GRAPH_API_BASE}/{self._ig_account_id}/media",
                    headers=headers,
                    params={
                        "fields": "id,caption,permalink,timestamp",
                        "limit": 10,
                    },
                )
                error_result = self._handle_graph_error(media_resp)
                if error_result is not None:
                    return error_result

                media_items = media_resp.json().get("data") or []
                items: List[NormalizedFeedback] = []

                for media in media_items:
                    media_id = media.get("id")
                    if not media_id:
                        continue
                    caption = (media.get("caption") or "").strip()
                    permalink = media.get("permalink")
                    caption_matches = self.text_matches_terms(caption, terms)

                    comments_resp = await client.get(
                        f"{META_GRAPH_API_BASE}/{media_id}/comments",
                        headers=headers,
                        params={
                            "fields": "id,text,timestamp,username",
                            "limit": 25,
                        },
                    )
                    error_result = self._handle_graph_error(comments_resp)
                    if error_result is not None:
                        return error_result

                    for comment in comments_resp.json().get("data") or []:
                        text = (comment.get("text") or "").strip()
                        if len(text) < 4:
                            continue
                        if not caption_matches and not self.text_matches_terms(text, terms):
                            continue

                        comment_id = comment.get("id")
                        username = comment.get("username")
                        items.append(
                            NormalizedFeedback(
                                source=self.platform_name,
                                external_id=str(comment_id) if comment_id else None,
                                content=text[:4000],
                                source_url=permalink,
                                author_name=str(username) if username else None,
                                author_handle=f"@{username}" if username else None,
                                original_created_at=self.parse_iso_timestamp(
                                    comment.get("timestamp")
                                ),
                            )
                        )
        except httpx.TimeoutException:
            msg = "Instagram Graph API request timed out."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )
        except httpx.RequestError as exc:
            logger.warning("Instagram network error: %s", exc.__class__.__name__)
            msg = "Network error communicating with Instagram Graph API."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )
        except ValueError:
            msg = "Instagram Graph API returned invalid JSON."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )

        return CollectionResult(
            platform_name=self.platform_name,
            status="success",
            message=f"Collected {len(items)} matching Instagram comment(s).",
            items=items,
        )

    def _handle_graph_error(self, response: httpx.Response) -> Optional[CollectionResult]:
        if response.status_code < 400:
            return None

        code = None
        message = f"Instagram Graph API error ({response.status_code})"
        try:
            err = response.json().get("error") or {}
            code = err.get("code")
            message = str(err.get("message") or message)
        except ValueError:
            pass

        if response.status_code == 429 or code in (4, 17, 32, 613):
            return CollectionResult(
                platform_name=self.platform_name,
                status="rate_limited",
                message=f"Instagram Graph API rate limit reached: {message}",
                error_message=message,
            )
        if response.status_code in (401, 403) or code in (10, 190, 200, 294):
            return CollectionResult(
                platform_name=self.platform_name,
                status="restricted",
                message=f"Instagram Graph API permission/token restriction: {message}",
                error_message=message,
            )
        return CollectionResult(
            platform_name=self.platform_name,
            status="error",
            message=message,
            error_message=message,
        )

