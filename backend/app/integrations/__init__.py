"""Registry for supported external feedback platform integrations."""

from typing import List

from app.config import Settings
from app.integrations.base import BasePlatformIntegration
from app.integrations.facebook import FacebookIntegration
from app.integrations.instagram import InstagramIntegration
from app.integrations.reddit import RedditIntegration
from app.integrations.youtube import YouTubeIntegration


def build_platform_integrations(settings: Settings) -> List[BasePlatformIntegration]:
    """Instantiate all supported external platform integrations."""
    return [
        RedditIntegration(settings),
        YouTubeIntegration(settings),
        InstagramIntegration(settings),
        FacebookIntegration(settings),
    ]

