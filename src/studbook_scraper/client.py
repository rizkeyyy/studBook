"""HTTP access with conservative rate limiting, Retry-After support, and circuit breaker."""

from __future__ import annotations

import random
import time

import httpx
from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from studbook_scraper.config import Settings

BASE_URL = "https://studbook.or.id/idn/engine/horse_data.php"

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class CircuitBreakerOpenError(RuntimeError):
    """Raised when consecutive blocking/server errors exceed the safety threshold."""


def _is_retryable_error(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in _RETRYABLE_STATUS_CODES
    return isinstance(exc, httpx.RequestError)


def _parse_retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("Retry-After")
    if not raw:
        return None
    try:
        seconds = float(raw.strip())
    except ValueError:
        return None
    return max(0.0, min(seconds, 120.0))


class StudbookClient:
    def __init__(
        self,
        settings: Settings,
        *,
        jitter_seconds: float = 0.5,
        max_consecutive_errors: int = 5,
    ) -> None:
        self._settings = settings
        self._minimum_interval = 1.0 / settings.requests_per_second
        self._jitter_seconds = max(0.0, jitter_seconds)
        self._max_consecutive_errors = max(1, max_consecutive_errors)
        self._consecutive_errors = 0
        self._last_request_at = 0.0
        self._client = httpx.Client(
            headers={"User-Agent": settings.user_agent},
            timeout=httpx.Timeout(
                connect=settings.connect_timeout_seconds,
                read=settings.read_timeout_seconds,
                write=settings.read_timeout_seconds,
                pool=settings.read_timeout_seconds,
            ),
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> StudbookClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _throttle(self) -> None:
        target_interval = self._minimum_interval
        if self._jitter_seconds > 0:
            target_interval += random.uniform(0.0, self._jitter_seconds)
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < target_interval:
            time.sleep(target_interval - elapsed)

    def fetch_horse_page(self, horse_id: int) -> str:
        if horse_id < 1:
            raise ValueError("horse_id must be positive")
        if self._consecutive_errors >= self._max_consecutive_errors:
            raise CircuitBreakerOpenError(
                f"Circuit breaker open after {self._consecutive_errors} consecutive errors"
            )

        retrying = Retrying(
            retry=retry_if_exception(_is_retryable_error),
            wait=wait_exponential_jitter(initial=2, max=60),
            stop=stop_after_attempt(max(1, self._settings.max_retries)),
            reraise=True,
        )
        try:
            for attempt in retrying:
                with attempt:
                    html = self._fetch_horse_page_once(horse_id)
                    self._consecutive_errors = 0
                    return html
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 404:
                # 404 means the ID is empty, not that the server is blocking us.
                self._consecutive_errors = 0
                raise
            self._record_failure()
            raise
        except httpx.HTTPError:
            self._record_failure()
            raise
        raise RuntimeError("Retry loop completed without returning or raising")

    def _record_failure(self) -> None:
        self._consecutive_errors += 1
        if self._consecutive_errors >= self._max_consecutive_errors:
            raise CircuitBreakerOpenError(
                f"Stopping crawl: {self._consecutive_errors} consecutive blocking/network errors"
            )

    def _fetch_horse_page_once(self, horse_id: int) -> str:
        self._throttle()
        response = self._client.get(BASE_URL, params={"hid": horse_id})
        self._last_request_at = time.monotonic()
        if response.status_code in _RETRYABLE_STATUS_CODES:
            retry_after = _parse_retry_after(response)
            if retry_after is not None and retry_after > 0:
                time.sleep(retry_after)
        response.raise_for_status()
        return response.text
