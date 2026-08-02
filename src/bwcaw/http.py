"""Shared HTTP client: browser-like headers, retry/backoff, per-URL memoization."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

DEFAULT_TIMEOUT = 30.0
MAX_RETRIES = 3
RETRY_BACKOFF = 0.5  # seconds, doubled each attempt


class FetchError(RuntimeError):
    """Raised when a URL cannot be fetched after all retries."""


class WebClient:
    """Thin httpx wrapper with browser headers, retries, and GET memoization."""

    def __init__(
        self,
        *,
        user_agent: str = BROWSER_UA,
        timeout: float = DEFAULT_TIMEOUT,
        referer: str | None = None,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        headers: dict[str, str] = {"User-Agent": user_agent}
        if referer:
            headers["Referer"] = referer
        self._client = httpx.Client(headers=headers, timeout=timeout, follow_redirects=True)
        self._max_retries = max_retries
        self._cache: dict[str, Any] = {}

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        """GET a URL and return parsed JSON. Memoized by URL + sorted params."""
        key = (url, tuple(sorted((params or {}).items())))
        if key in self._cache:
            return self._cache[key]
        response = self._get_with_retry(url, params)
        response.raise_for_status()
        data = response.json()
        self._cache[key] = data
        return data

    def get_text(self, url: str, params: dict[str, Any] | None = None) -> str:
        """GET a URL and return response text. Memoized by URL + sorted params."""
        key = (url, tuple(sorted((params or {}).items())))
        if key in self._cache:
            return self._cache[key]
        response = self._get_with_retry(url, params)
        response.raise_for_status()
        text = response.text
        self._cache[key] = text
        return text

    def _get_with_retry(self, url: str, params: dict[str, Any] | None) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                response = self._client.get(url, params=params)
                if response.status_code < 500:
                    return response
                last_exc = FetchError(f"server error {response.status_code} for {url}")
                logger.warning(
                    "GET %s -> %s (attempt %d/%d)",
                    url,
                    response.status_code,
                    attempt,
                    self._max_retries,
                )
            except httpx.HTTPError as exc:
                last_exc = exc
                logger.warning(
                    "GET %s failed: %s (attempt %d/%d)",
                    url,
                    exc,
                    attempt,
                    self._max_retries,
                )
            if attempt < self._max_retries:
                time.sleep(RETRY_BACKOFF * (2 ** (attempt - 1)))
        raise FetchError(f"failed to fetch {url}: {last_exc}")

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> WebClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
