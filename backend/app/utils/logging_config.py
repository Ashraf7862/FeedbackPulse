"""Logging setup for Product Manager backend."""

import logging
import sys


def configure_logging(debug: bool = False) -> None:
    """Configure application logging without leaking secrets."""
    level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        stream=sys.stdout,
        force=True,
    )
    # Keep noisy HTTP client request URL logging suppressed so keys/tokens never appear
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

