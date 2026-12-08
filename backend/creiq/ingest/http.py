"""HTTP helpers for ingestion: cached file downloads and JSON requests with retries."""

import hashlib
import time
from pathlib import Path

import httpx

from creiq.config import get_settings

USER_AGENT = "creiq-ingest/0.1"
_RETRY_STATUS = {429, 500, 502, 503, 504}


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT})


def download(url: str, *, refresh: bool = False) -> Path:
    """Download `url` into the cache directory and return the local path."""
    cache_dir = get_settings().cache_dir
    cache_dir.mkdir(parents=True, exist_ok=True)
    name = url.rstrip("/").rsplit("/", 1)[-1]
    target = cache_dir / f"{hashlib.sha256(url.encode()).hexdigest()[:12]}-{name}"
    if target.exists() and not refresh:
        return target
    partial = target.with_suffix(target.suffix + ".part")
    for attempt in range(4):
        try:
            with _client(600) as client, client.stream("GET", url) as response:
                response.raise_for_status()
                with partial.open("wb") as fh:
                    for chunk in response.iter_bytes(1 << 20):
                        fh.write(chunk)
            partial.replace(target)
            return target
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if attempt == 3 or (status is not None and status not in _RETRY_STATUS):
                raise
            time.sleep(2**attempt * 2)
    raise AssertionError("unreachable")


def get_json(url: str, params: dict | None = None) -> dict:
    for attempt in range(5):
        try:
            with _client(120) as client:
                response = client.get(url, params=params)
                response.raise_for_status()
                payload = response.json()
            # ArcGIS reports errors with HTTP 200 and an "error" object.
            if isinstance(payload, dict) and "error" in payload:
                raise RuntimeError(f"service error from {url}: {payload['error']}")
            return payload
        except (httpx.TransportError, httpx.HTTPStatusError, ValueError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if attempt == 4 or (status is not None and status not in _RETRY_STATUS):
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def post_json(url: str, payload: dict) -> dict:
    """POST a JSON request to an API that accepts public, keyless queries."""
    for attempt in range(5):
        try:
            with _client(120) as client:
                response = client.post(url, json=payload)
                response.raise_for_status()
                return response.json()
        except (httpx.TransportError, httpx.HTTPStatusError, ValueError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if attempt == 4 or (status is not None and status not in _RETRY_STATUS):
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")
