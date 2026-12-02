"""Official Reddit Data API integration using OAuth 2.0 client credentials."""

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

REDDIT_TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
REDDIT_OAUTH_API_BASE = "https://oauth.reddit.com"


class RedditIntegration(BasePlatformIntegration):
    """Collects public submissions mentioning a product via Reddit OAuth2 API."""

    platform_name = "reddit"
    display_name = "Reddit"

    def __init__(
        self,
        settings: Settings,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self._client_id = settings.reddit_client_id
        self._client_secret = settings.reddit_client_secret
        self._user_agent = settings.reddit_user_agent or "ProductManager/1.0"
        self._transport = transport

    def check_configuration(self) -> Tuple[str, str]:
        if not self._client_id or not self._client_secret:
            return (
                "unconfigured",
                "Missing REDDIT_CLIENT_ID and/or REDDIT_CLIENT_SECRET on the backend. "
                "Reddit requires OAuth 2.0 credentials and Responsible Builder Policy approval "
                "(unauthenticated .json scraping is prohibited).",
            )
        return (
            "configured",
            "Reddit OAuth 2.0 client credentials configured on backend (subject to 100 QPM free tier / policy limits).",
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
        if not terms:
            return CollectionResult(
                platform_name=self.platform_name,
                status="success",
                message="No search keywords configured for product.",
                items=[],
            )

        query = " OR ".join(f'"{term}"' if " " in term else term for term in terms[:4])
        headers = {"User-Agent": self._user_agent}

        try:
            async with httpx.AsyncClient(timeout=20.0, transport=self._transport) as client:
                token_resp = await client.post(
                    REDDIT_TOKEN_URL,
                    auth=(self._client_id or "", self._client_secret or ""),
                    data={"grant_type": "client_credentials"},
                    headers=headers,
                )
                if token_resp.status_code in (401, 403):
                    msg = (
                        f"Reddit OAuth authentication rejected ({token_resp.status_code}). "
                        "Verify client credentials and Reddit Data API app approval."
                    )
                    return CollectionResult(
                        platform_name=self.platform_name,
                        status="restricted",
                        message=msg,
                        error_message=msg,
                    )
                if token_resp.status_code == 429:
                    msg = "Reddit OAuth endpoint rate-limited the request (HTTP 429)."
                    return CollectionResult(
                        platform_name=self.platform_name,
                        status="rate_limited",
                        message=msg,
                        error_message=msg,
                    )
                token_resp.raise_for_status()
                access_token = token_resp.json().get("access_token")
                if not access_token:
                    msg = "Reddit OAuth response did not contain an access_token."
                    return CollectionResult(
                        platform_name=self.platform_name,
                        status="error",
                        message=msg,
                        error_message=msg,
                    )

                search_resp = await client.get(
                    f"{REDDIT_OAUTH_API_BASE}/search",
                    headers={
                        "Authorization": f"bearer {access_token}",
                        "User-Agent": self._user_agent,
                    },
                    params={
                        "q": query,
                        "sort": "new",
                        "limit": 25,
                        "type": "link",
                    },
                )
        except httpx.TimeoutException:
            msg = "Reddit API request timed out."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )
        except httpx.RequestError as exc:
            logger.warning("Reddit network error: %s", exc.__class__.__name__)
            msg = "Network error communicating with Reddit Data API."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )

        if search_resp.status_code in (401, 403):
            msg = f"Reddit API access restricted ({search_resp.status_code})."
            return CollectionResult(
                platform_name=self.platform_name,
                status="restricted",
                message=msg,
                error_message=msg,
            )
        if search_resp.status_code == 429:
            msg = "Reddit API rate limit exceeded (HTTP 429)."
            return CollectionResult(
                platform_name=self.platform_name,
                status="rate_limited",
                message=msg,
                error_message=msg,
            )
        if search_resp.status_code >= 400:
            msg = f"Reddit API returned HTTP {search_resp.status_code}."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )

        try:
            payload = search_resp.json()
            children = (payload.get("data") or {}).get("children") or []
        except ValueError:
            msg = "Reddit API returned invalid JSON."
            return CollectionResult(
                platform_name=self.platform_name,
                status="error",
                message=msg,
                error_message=msg,
            )

        items: List[NormalizedFeedback] = []
        for child in children:
            data = child.get("data") or {}
            title = (data.get("title") or "").strip()
            selftext = (data.get("selftext") or "").strip()
            combined = f"{title}\n\n{selftext}".strip() if selftext else title
            if len(combined) < 5:
                continue

            external_id = data.get("name") or data.get("id")
            permalink = data.get("permalink")
            source_url = f"https://www.reddit.com{permalink}" if permalink else None
            author = data.get("author")

            items.append(
                NormalizedFeedback(
                    source=self.platform_name,
                    external_id=str(external_id) if external_id else None,
                    content=combined[:4000],
                    source_url=source_url,
                    author_name=str(author) if author else None,
                    author_handle=f"u/{author}" if author and author != "[deleted]" else None,
                    original_created_at=self.parse_unix_timestamp(data.get("created_utc")),
                )
            )

        return CollectionResult(
            platform_name=self.platform_name,
            status="success",
            message=f"Collected {len(items)} candidate item(s) from Reddit.",
            items=items,
        )

