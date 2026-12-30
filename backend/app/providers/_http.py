"""Shared async HTTP JSON & binary fetch helpers using httpx (with stdlib fallback for unit test sandboxes)."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Callable, Coroutine
from urllib.parse import urlencode
from urllib.request import Request as UrlRequest, urlopen

try:
    import httpx
except ImportError:  # pragma: no cover - httpx is always installed in Docker runtime
    httpx = None  # type: ignore[assignment]

AsyncRequestFn = Callable[
    [str, str, dict[str, str] | None, dict[str, Any] | None, dict[str, Any] | None],
    Coroutine[Any, Any, dict[str, Any]],
]

AsyncHtmlRequestFn = Callable[
    [str, dict[str, str] | None, dict[str, Any] | None],
    Coroutine[Any, Any, tuple[str, str]],
]

USER_AGENT = "Centerfold/0.4.0 (+https://localhost; self-hosted media archive)"
BROWSER_HTML_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:132.0) Gecko/20100101 Firefox/132.0"
)


async def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    merged_headers = {"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})}

    if httpx is not None:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.request(
                method,
                url,
                headers=merged_headers,
                params=params,
                json=json_body,
            )
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, dict) else {"data": data}

    # Stdlib fallback (for offline/sandbox environments without httpx)
    def _sync_call() -> dict[str, Any]:
        target = url
        if params:
            sep = "&" if "?" in target else "?"
            target = f"{target}{sep}{urlencode(params, doseq=True)}"
        payload = json.dumps(json_body).encode("utf-8") if json_body is not None else None
        req_headers = dict(merged_headers)
        if payload is not None:
            req_headers["Content-Type"] = "application/json"
        req = UrlRequest(target, data=payload, headers=req_headers, method=method.upper())
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - caller validates https URL
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {"data": parsed}

    return await asyncio.to_thread(_sync_call)


async def request_html(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float = 20.0,
    max_bytes: int = 5 * 1024 * 1024,
) -> tuple[str, str]:
    """Fetch an HTML document over http(s) returning (html_text, final_url) with a strict byte ceiling."""
    if not url.lower().startswith(("https://", "http://")):
        raise ValueError("HTML fetch URL must use http:// or https://.")

    merged_headers = {
        "User-Agent": BROWSER_HTML_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        **(headers or {}),
    }

    if httpx is not None:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            async with client.stream("GET", url, headers=merged_headers, params=params) as resp:
                resp.raise_for_status()
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes(65536):
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError("HTML response exceeds 5 MB safety limit.")
                    chunks.append(chunk)
                encoding = resp.encoding or "utf-8"
                text = b"".join(chunks).decode(encoding, errors="replace")
                return text, str(resp.url)

    def _sync_html() -> tuple[str, str]:
        target = url
        if params:
            sep = "&" if "?" in target else "?"
            target = f"{target}{sep}{urlencode(params, doseq=True)}"
        req = UrlRequest(target, headers=merged_headers, method="GET")
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - scheme validated above
            raw = resp.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise ValueError("HTML response exceeds 5 MB safety limit.")
            final_url = resp.geturl() or target
            return raw.decode("utf-8", errors="replace"), final_url

    return await asyncio.to_thread(_sync_html)


async def fetch_image_bytes(
    url: str,
    *,
    max_bytes: int = 15 * 1024 * 1024,
    timeout: float = 20.0,
) -> tuple[bytes, str]:
    """Download a portrait image over https:// with a strict byte ceiling."""
    if not url.lower().startswith(("https://", "http://")):
        raise ValueError("Portrait URL must use http:// or https://.")

    headers = {"User-Agent": USER_AGENT, "Accept": "image/*,*/*;q=0.8"}

    if httpx is not None:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            async with client.stream("GET", url, headers=headers) as resp:
                resp.raise_for_status()
                content_type = resp.headers.get("content-type", "image/jpeg").split(";")[0].strip().lower()
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes(65536):
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError("Portrait image exceeds 15 MB safety limit.")
                    chunks.append(chunk)
                return b"".join(chunks), content_type

    def _sync_fetch() -> tuple[bytes, str]:
        req = UrlRequest(url, headers=headers, method="GET")
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - scheme validated above
            content_type = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip().lower()
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError("Portrait image exceeds 15 MB safety limit.")
            return data, content_type

    return await asyncio.to_thread(_sync_fetch)
