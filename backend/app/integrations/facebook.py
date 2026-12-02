"""Official Facebook Graph API integration (managed Page / App-Reviewed PPCA scoped)."""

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


class FacebookIntegration(BasePlatformIntegration):
    """Collects Page post comments via the official Facebook Graph API.

    Meta prohibits arbitrary platform-wide keyword searches across public Facebook
    posts. Comment access requires a managed Page token (pages_read_engagement) or
    App Review approval for Page Public Content Access (PPCA).
    """

    platform_name = "facebook"
    display_name = "Facebook"

    def __init__(
        self,
        settings: Settings,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self._page_token = settings.facebook_page_access_token
        self._page_id = settings.facebook_page_id
        self._transport = transport

    def check_configuration(self) -> Tuple[str, str]:
        if not self._page_token or not self._page_id:
            return (
                "unconfigured",
                "Missing FACEBOOK_PAGE_ACCESS_TOKEN and/or FACEBOOK_PAGE_ID. "
                "Facebook Graph API prohibits unrestricted public searches; reading Page posts "
                "and comments requires Page management permissions (pages_read_engagement) or "
                "App Review approval for Page Public Content Access (PPCA).",
            )
        return (
            "configured",
            "Facebook Graph API Page credentials configured on backend.",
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
        headers = {"Authorization": f"Bearer {self._page_token}"}

        try:
            async with httpx.AsyncClient(timeout=20.0, transport=self._transport) as client:
                posts_resp = await client.get(
                    f"{META_GRAPH_API_BASE}/{self._page_id}/posts",
                    headers=headers,
                    params={
                        "fields": "id,message,permalink_url,created_time",
                        "limit": 10,
                    },
                )
                error_result = self._handle_graph_error(posts_resp)
                if error_result is not None:
                    return error_result

                posts = posts_resp.json().get("data") or []
                items: List[NormalizedFeedback] = []

                for post in posts:
                    post_id = post.get("id")
                    if not post_id:
                        continue
                    post_message = (post.get("message") or "").strip()
                    permalink = post.get("permalink_url")
                    post_matches = self.text_matches_terms(post_message, terms)

                    comments_resp = await client.get(
                        f"{META_GRAPH_API_BASE}/{post_id}/comments",
                        headers=headers,
                        params={
                            "fields": "id,message,created_time,from",
                            "limit": 25,
                        },
                    )
                    error_result = self._handle_graph_error(comments_resp)
                    if error_result is not None:
                        return error_result

                    for comment in comments_resp.json().get("data") or []:
                        text = (comment.get("message") or "").strip()
                        if len(text) < 4:
                            continue
                        if not post_matches and not self.text_matches_terms(text, terms):
                            continue

                        comment_id = comment.get("id")
                        author = (comment.get("from") or {}).get("name")
                        items.append(
                            NormalizedFeedback(
                                source=self.platform_name,
                                external_id=str(comment_id) if comment_id else None,
                                content=text[:4000],
                                source_url=permalink,
                                author_name=str(author) if author else None,
                                author_handle=None,
                                original_created_at=self.parse_iso_timestamp(
                                    comment.get("created_time")
                                ),
                            )
                        )
        except httpx.TimeoutException:
            msg = "Facebook Graph API request timed out."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )
        except httpx.RequestError as exc:
            logger.warning("Facebook network error: %s", exc.__class__.__name__)
            msg = "Network error communicating with Facebook Graph API."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )
        except ValueError:
            msg = "Facebook Graph API returned invalid JSON."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )

        return CollectionResult(
            platform_name=self.platform_name,
            status="success",
            message=f"Collected {len(items)} matching Facebook comment(s).",
            items=items,
        )

    def _handle_graph_error(self, response: httpx.Response) -> Optional[CollectionResult]:
        if response.status_code < 400:
            return None

        code = None
        message = f"Facebook Graph API error ({response.status_code})"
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
                message=f"Facebook Graph API rate limit reached: {message}",
                error_message=message,
            )
        if response.status_code in (401, 403) or code in (10, 190, 200):
            return CollectionResult(
                platform_name=self.platform_name,
                status="restricted",
                message=f"Facebook Graph API permission/token restriction: {message}",
                error_message=message,
            )
        return CollectionResult(
            platform_name=self.platform_name,
            status="error",
            message=message,
            error_message=message,
        )

