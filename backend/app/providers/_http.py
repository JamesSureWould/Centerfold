"""Shared async HTTP JSON & binary fetch helpers using httpx (with stdlib fallback for unit test sandboxes)."""

from __future__ import annotations

import asyncio
import json
import time
from http.cookiejar import MozillaCookieJar
from pathlib import Path
from typing import Any, Callable, Coroutine
from urllib.parse import urlencode, urlparse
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
    headers: dict[str, str] | None = None,
    max_bytes: int = 15 * 1024 * 1024,
    timeout: float = 20.0,
) -> tuple[bytes, str]:
    """Download an image over http(s) with a strict byte ceiling and optional custom headers."""
    if not url.lower().startswith(("https://", "http://")):
        raise ValueError("Image URL must use http:// or https://.")

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    default_ua = BROWSER_HTML_USER_AGENT if host.endswith("babepedia.com") else USER_AGENT
    merged_headers: dict[str, str] = {
        "User-Agent": default_ua,
        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    }
    if host.endswith("babepedia.com"):
        merged_headers["Referer"] = "https://www.babepedia.com/"
    if headers:
        merged_headers.update(headers)

    if httpx is not None:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            async with client.stream("GET", url, headers=merged_headers) as resp:
                resp.raise_for_status()
                content_type = resp.headers.get("content-type", "image/jpeg").split(";")[0].strip().lower()
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes(65536):
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError("Image exceeds safety size limit.")
                    chunks.append(chunk)
                return b"".join(chunks), content_type

    def _sync_fetch() -> tuple[bytes, str]:
        req = UrlRequest(url, headers=merged_headers, method="GET")
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310 - scheme validated above
            content_type = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip().lower()
            data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ValueError("Image exceeds safety size limit.")
            return data, content_type

    return await asyncio.to_thread(_sync_fetch)


def load_cookie_header(cookies_path: Path | None, target_url: str) -> str | None:
    """
    Safely read a Netscape-format cookies.txt file and return a 'Cookie' HTTP header string
    containing cookies matching target_url's domain and path. Returns None if file is absent,
    empty, malformed, or has no matching cookies.
    """
    if cookies_path is None:
        return None
    try:
        resolved = cookies_path.resolve()
        if not resolved.is_file() or resolved.stat().st_size == 0:
            return None
        parsed = urlparse(target_url)
        host = (parsed.hostname or "").lower()
        req_path = parsed.path or "/"
        is_https = parsed.scheme.lower() == "https"
        if not host:
            return None

        jar = MozillaCookieJar()
        jar.load(str(resolved), ignore_discard=True, ignore_expires=True)
        now = time.time()
        pairs: list[str] = []
        seen_names: set[str] = set()
        for cookie in jar:
            if cookie.expires is not None and cookie.expires > 0 and cookie.expires < now:
                continue
            if cookie.secure and not is_https:
                continue
            c_domain = (cookie.domain or "").lstrip(".").lower()
            if not c_domain:
                continue
            if host != c_domain and not host.endswith(f".{c_domain}"):
                continue
            c_path = cookie.path or "/"
            if not req_path.startswith(c_path):
                continue
            if cookie.name and cookie.name not in seen_names:
                seen_names.add(cookie.name)
                pairs.append(f"{cookie.name}={cookie.value}")
        return "; ".join(pairs) if pairs else None
    except Exception:
        return None

