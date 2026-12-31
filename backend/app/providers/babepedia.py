"""Babepedia HTML metadata provider using httpx + BeautifulSoup4 with polite rate limiting and /config/cache/providers/ caching."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Coroutine
from urllib.parse import quote, unquote, urlencode, urljoin, urlparse

from app.providers._http import AsyncHtmlRequestFn, request_html
from app.providers.base import (
    DiscoverFilters,
    ExternalIdRef,
    MetadataProvider,
    ProviderProfile,
    ProviderSearchResult,
    compute_age_from_birthdate,
    score_search_result,
)
from app.providers.config_store import ProviderConfigStore

try:
    from bs4 import BeautifulSoup  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - beautifulsoup4 is installed in Docker runtime
    BeautifulSoup = None

logger = logging.getLogger("centerfold.providers.babepedia")

BABEPEDIA_BASE_URL = "https://www.babepedia.com"
BABEPEDIA_SEARCH_URL = f"{BABEPEDIA_BASE_URL}/search/"
BABEPEDIA_TRENDING_URL = f"{BABEPEDIA_BASE_URL}/top100"

_BABE_SLUG_RE = re.compile(r"/babe/([^/?#]+)")
_BIRTHDAY_RE = re.compile(r"/birthdays/(\d{1,2})-(\d{1,2})")
_BIRTHYEAR_RE = re.compile(r"/born-in-the-year/(\d{4})")
_SHOWTHUMBS_RE = re.compile(r"""showthumbs\(\s*["']([^"']+)["']""")
_IMDB_ID_RE = re.compile(r"(nm\d{5,12})", re.IGNORECASE)
_BIO_AKA_RE = re.compile(r"\balso known as\s+([A-Za-z0-9_.\-]{3,40})\b", re.IGNORECASE)
_MONTH_MAP = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
_BORN_TEXT_RE = re.compile(
    r"(\d{1,2})(?:st|nd|rd|th)?\s+of\s+([A-Za-z]+)\s+(\d{4})",
    re.IGNORECASE,
)

# Affiliate / tracking path prefixes to ignore when collecting social & source links
_IGNORED_PATH_PREFIXES = ("/ofclick", "/onlyfansclick", "/visit/", "/go/", "/ads/")

# Social icon classes on `#socialicons a.proficon` mapped to (external_id provider, include_in_source_urls)
_SOCIAL_CLASS_MAP: dict[str, tuple[str, bool]] = {
    "instagram": ("instagram", True),
    "x": ("twitter", True),
    "twitter": ("twitter", True),
    "tiktok": ("tiktok", True),
    "youtube": ("youtube", True),
    "twitch": ("twitch", True),
    "reddit": ("reddit", True),
    "patreon": ("patreon", True),
    "fansly": ("fansly", False),
    "onlyfans": ("onlyfans", False),
    "imdb": ("imdb_id", False),
    "facebook": ("facebook", False),
    "snapchat": ("snapchat", False),
    "www": ("website", True),
}


# ---------------------------------------------------------------------------
# Lightweight stdlib DOM fallback (used ONLY when bs4 is absent in sandbox tests)
# Supports the exact CSS selectors used by BabepediaProvider so unit tests
# exercise the identical selector strings as BeautifulSoup4 in Docker.
# ---------------------------------------------------------------------------

_VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})


class _MiniNode:
    __slots__ = ("tag", "attrs", "children", "parent", "text")

    def __init__(self, tag: str, attrs: dict[str, str] | None = None, text: str = "") -> None:
        self.tag = tag
        self.attrs = attrs or {}
        self.children: list[_MiniNode] = []
        self.parent: _MiniNode | None = None
        self.text = text

    def get(self, attr: str, default: Any = None) -> Any:
        if attr == "class":
            raw = self.attrs.get("class")
            return raw.split() if raw else default
        return self.attrs.get(attr, default)

    def get_text(self, separator: str = "", strip: bool = False) -> str:
        parts: list[str] = []

        def _walk(node: _MiniNode) -> None:
            if node.tag == "#text":
                parts.append(node.text)
            elif node.tag == "br":
                parts.append("\n")
            else:
                for child in node.children:
                    _walk(child)

        _walk(self)
        joined = separator.join(parts) if separator else "".join(parts)
        return joined.strip() if strip else joined

    def _matches_simple(self, token: str) -> bool:
        if self.tag.startswith("#"):
            return False
        # Parse tag, #id, .class, [attr], [attr="val"], [attr^="val"]
        rest = token
        attrs_checks: list[tuple[str, str | None, str | None]] = []
        while "[" in rest:
            start = rest.index("[")
            end = rest.index("]", start)
            expr = rest[start + 1 : end].strip()
            rest = rest[:start] + rest[end + 1 :]
            if "^=" in expr:
                k, v = expr.split("^=", 1)
                attrs_checks.append((k.strip(), "^=", v.strip().strip("\"'")))
            elif "=" in expr:
                k, v = expr.split("=", 1)
                attrs_checks.append((k.strip(), "=", v.strip().strip("\"'")))
            else:
                attrs_checks.append((expr, None, None))

        classes: list[str] = []
        target_id: str | None = None
        target_tag: str | None = None

        parts = re.split(r"([#.])", rest)
        if parts and parts[0]:
            target_tag = parts[0].lower()
        idx = 1
        while idx < len(parts):
            sigil = parts[idx]
            val = parts[idx + 1] if idx + 1 < len(parts) else ""
            if sigil == "#":
                target_id = val
            elif sigil == ".":
                classes.append(val)
            idx += 2

        if target_tag and self.tag != target_tag:
            return False
        if target_id and self.attrs.get("id") != target_id:
            return False
        if classes:
            node_classes = set((self.attrs.get("class") or "").split())
            if not all(c in node_classes for c in classes):
                return False
        for k, op, v in attrs_checks:
            if k not in self.attrs:
                return False
            actual = self.attrs.get(k, "")
            if op == "=" and actual != v:
                return False
            if op == "^=" and (v is None or not actual.startswith(v)):
                return False
        return True

    def _descendants(self) -> list[_MiniNode]:
        out: list[_MiniNode] = []
        stack = list(reversed(self.children))
        while stack:
            cur = stack.pop()
            if not cur.tag.startswith("#"):
                out.append(cur)
                if cur.children:
                    stack.extend(reversed(cur.children))
        return out

    def select(self, selector: str) -> list[_MiniNode]:
        results: list[_MiniNode] = []
        seen: set[int] = set()
        for branch in selector.split(","):
            tokens = branch.strip().split()
            if not tokens:
                continue
            current = [self]
            for tok in tokens:
                next_matches: list[_MiniNode] = []
                for root in current:
                    for desc in root._descendants():
                        if desc._matches_simple(tok):
                            next_matches.append(desc)
                current = next_matches
            for node in current:
                nid = id(node)
                if nid not in seen:
                    seen.add(nid)
                    results.append(node)
        return results

    def select_one(self, selector: str) -> _MiniNode | None:
        matches = self.select(selector)
        return matches[0] if matches else None

    def find_parent(self, id: str | None = None) -> _MiniNode | None:  # noqa: A002
        cur = self.parent
        while cur is not None:
            if id is not None and cur.attrs.get("id") == id:
                return cur
            cur = cur.parent
        return None


class _MiniHTMLBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _MiniNode("#document")
        self._stack: list[_MiniNode] = [self.root]
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        attr_map = {k.lower(): (v if v is not None else "") for k, v in attrs}
        node = _MiniNode(t, attr_map)
        parent = self._stack[-1]
        node.parent = parent
        parent.children.append(node)
        if t not in _VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style") or self._skip_depth > 0:
            return
        attr_map = {k.lower(): (v if v is not None else "") for k, v in attrs}
        node = _MiniNode(t, attr_map)
        parent = self._stack[-1]
        node.parent = parent
        parent.children.append(node)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == t:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0 or not data:
            return
        parent = self._stack[-1]
        node = _MiniNode("#text", text=data)
        node.parent = parent
        parent.children.append(node)


def _make_soup(html: str) -> Any:
    if BeautifulSoup is not None:
        return BeautifulSoup(html, "html.parser")
    parser = _MiniHTMLBuilder()
    parser.feed(html)
    parser.close()
    return parser.root


# ---------------------------------------------------------------------------
# Pure HTML parsing helpers (exact Babepedia CSS selectors)
# ---------------------------------------------------------------------------


def _normalize_url(raw_href: str | None) -> str | None:
    if not raw_href:
        return None
    cleaned = raw_href.strip()
    if not cleaned or cleaned.startswith(("#", "javascript:", "mailto:")):
        return None
    if cleaned.startswith("//"):
        cleaned = f"https:{cleaned}"
    absolute = urljoin(f"{BABEPEDIA_BASE_URL}/", cleaned)
    parsed = urlparse(absolute)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    # Safely percent-encode spaces in Babepedia /pics/ paths (e.g. "/pics/Autumn Falls_thumb3.jpg")
    encoded_path = quote(unquote(parsed.path), safe="/:@!$&'()*+,;=-._~")
    rebuilt = f"{parsed.scheme}://{parsed.netloc}{encoded_path}"
    if parsed.query:
        rebuilt = f"{rebuilt}?{parsed.query}"
    return rebuilt


def _extract_slug_from_href(href: str | None) -> str | None:
    if not href:
        return None
    match = _BABE_SLUG_RE.search(href)
    if not match:
        return None
    slug = unquote(match.group(1)).strip().strip("/")
    if not slug or ".." in slug or "/" in slug:
        return None
    return slug


def _sanitize_slug_input(raw_slug: str) -> str:
    cleaned = (raw_slug or "").strip()
    if not cleaned:
        raise ValueError("Babepedia slug cannot be empty.")
    extracted = _extract_slug_from_href(cleaned)
    if extracted:
        cleaned = extracted
    cleaned = cleaned.strip("/")
    if ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        raise ValueError(f"Invalid Babepedia slug '{raw_slug}'.")
    return cleaned.replace(" ", "_")


def _is_ignored_affiliate(href: str) -> bool:
    parsed = urlparse(href)
    path_lower = parsed.path.lower()
    if any(path_lower.startswith(prefix) for prefix in _IGNORED_PATH_PREFIXES):
        return True
    return False


def _extract_handle(url: str, platform: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    if platform == "imdb_id":
        m = _IMDB_ID_RE.search(path)
        return m.group(1) if m else path
    if platform == "website":
        return parsed.netloc.lower().removeprefix("www.")
    if not path:
        return parsed.netloc.lower()
    first = path.split("/")[0]
    if first.lower() in ("u", "user", "users", "channel", "c", "onlyfans", "babe", "boobs") and "/" in path:
        return path.split("/", 1)[1].split("/")[0].lstrip("@")
    return first.lstrip("@")


def _extract_birthdate(value_node: Any) -> str | None:
    """Parse Babepedia Born field: <a href='/birthdays/30-06'>30th of June</a> <a href='/born-in-the-year/2002'>2002</a>."""
    day: int | None = None
    month: int | None = None
    year: int | None = None

    for anchor in value_node.select("a[href]"):
        href = str(anchor.get("href") or "")
        bday = _BIRTHDAY_RE.search(href)
        if bday:
            day = int(bday.group(1))
            month = int(bday.group(2))
        byear = _BIRTHYEAR_RE.search(href)
        if byear:
            year = int(byear.group(1))

    if year and month and day and 1 <= month <= 12 and 1 <= day <= 31:
        return f"{year:04d}-{month:02d}-{day:02d}"

    # Text fallback: "Sunday 30th of June 2002"
    text = value_node.get_text(" ", strip=True)
    m = _BORN_TEXT_RE.search(text)
    if m:
        d = int(m.group(1))
        mo = _MONTH_MAP.get(m.group(2).lower())
        y = int(m.group(3))
        if mo and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    return None


def _extract_bio_text(bio_node: Any) -> str:
    if bio_node is None:
        return ""
    # Replace <br> with newline in BeautifulSoup trees (MiniNode already handles <br>)
    if BeautifulSoup is not None and hasattr(bio_node, "find_all"):
        for br in bio_node.find_all("br"):
            br.replace_with("\n")
    raw = bio_node.get_text("", strip=False)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.splitlines()]
    return "\n".join(ln for ln in lines if ln).strip()


def _parse_aliases_text(raw_text: str, display_name: str) -> list[str]:
    cleaned = re.sub(r"^(?:a\.?k\.?a\.?|also known as)\s*:?\s*", "", raw_text.strip(), flags=re.IGNORECASE)
    parts = re.split(r"[,;·|/]+", cleaned)
    aliases: list[str] = []
    seen = {display_name.strip().lower()}
    for part in parts:
        token = re.sub(r"\s+", " ", part).strip(" -–—\"'")
        if len(token) < 2:
            continue
        low = token.lower()
        if low not in seen:
            seen.add(low)
            aliases.append(token)
    return aliases


def parse_profile_html(
    html: str,
    *,
    requested_slug: str | None = None,
    final_url: str | None = None,
) -> ProviderProfile | None:
    """Parse a Babepedia profile page (/babe/<Slug>) using exact DOM selectors."""
    soup = _make_soup(html)

    name_el = soup.select_one("h1#babename")
    if name_el is None:
        return None
    display_name = re.sub(r"\s+", " ", name_el.get_text(" ", strip=True)).strip()
    if not display_name:
        return None

    # Resolve canonical slug from <link rel="canonical">, og:url, final_url, or requested_slug
    canonical_el = soup.select_one('link[rel="canonical"][href]')
    og_url_el = soup.select_one('meta[property="og:url"][content]')
    canonical_href = (
        str(canonical_el.get("href") or "") if canonical_el else ""
    ) or (
        str(og_url_el.get("content") or "") if og_url_el else ""
    ) or (final_url or "")

    slug = (
        _extract_slug_from_href(canonical_href)
        or (requested_slug.strip() if requested_slug else None)
        or display_name.replace(" ", "_")
    )
    profile_url = f"{BABEPEDIA_BASE_URL}/babe/{quote(slug, safe='_-')}"

    # Aliases: exact `#name-block #aka` / `#aliasinfo`, plus "also known as <handle>" fallback in `#biotext`
    aliases: list[str] = []
    seen_aliases = {display_name.lower()}
    for selector in ("#name-block #aka", "#aka", "#aliasinfo"):
        aka_el = soup.select_one(selector)
        if aka_el is not None:
            for alias in _parse_aliases_text(aka_el.get_text(" ", strip=True), display_name):
                if alias.lower() not in seen_aliases:
                    seen_aliases.add(alias.lower())
                    aliases.append(alias)

    # Biography: exact `p#biotext`
    bio = _extract_bio_text(soup.select_one("p#biotext"))
    if bio:
        for match in _BIO_AKA_RE.finditer(bio):
            candidate = match.group(1).strip(".,;:\"'")
            if len(candidate) >= 3 and candidate.lower() not in seen_aliases:
                seen_aliases.add(candidate.lower())
                aliases.append(candidate)

    # Primary portrait (full-resolution `#profimg a.img[href]` + thumbnail fallback)
    avatar_url: str | None = None
    cover_url: str | None = None
    prof_anchor = soup.select_one("#profimg a.img[href]")
    if prof_anchor is not None:
        anchor_classes = set(prof_anchor.get("class") or [])
        if "noimg" not in anchor_classes and "noimgnew" not in anchor_classes:
            avatar_url = _normalize_url(str(prof_anchor.get("href") or ""))
            cover_url = avatar_url

    prof_thumb_img = soup.select_one("#profimg img.thumbnail")
    if prof_thumb_img is not None:
        thumb_src = _normalize_url(
            str(prof_thumb_img.get("src") or prof_thumb_img.get("data-src") or "")
        )
        if not avatar_url:
            avatar_url = thumb_src
        if not cover_url:
            cover_url = thumb_src

    if not avatar_url:
        og_img = soup.select_one('meta[property="og:image"][content]')
        if og_img is not None:
            avatar_url = _normalize_url(str(og_img.get("content") or ""))
            cover_url = avatar_url

    # Personal info grid: exact `#personal-info-block .info-grid .info-item`
    birthdate: str | None = None
    country: str | None = None
    info_fields: dict[str, str] = {}

    for item in soup.select("#personal-info-block .info-grid .info-item"):
        label_el = item.select_one("span.label")
        value_el = item.select_one("span.value")
        if label_el is None or value_el is None:
            continue
        label_key = label_el.get_text(" ", strip=True).rstrip(":").strip().lower()
        value_text = re.sub(r"\s+", " ", value_el.get_text(" ", strip=True)).strip()
        if not label_key or not value_text:
            continue

        if label_key == "born":
            birthdate = _extract_birthdate(value_el)
            info_fields["born_text"] = value_text
        elif label_key == "birthplace":
            info_fields["birthplace"] = value_text
            country_link = value_el.select_one('a[href^="/topbabespercountry/"]')
            if country_link is not None:
                country = country_link.get_text(" ", strip=True) or country
            elif "," in value_text:
                country = value_text.split(",")[-1].strip() or country
            else:
                country = value_text
        elif label_key == "nationality":
            info_fields["nationality"] = value_text.strip("() ")
            if not country:
                country = value_text.strip("() ")
        else:
            norm_key = re.sub(r"[^a-z0-9]+", "_", label_key).strip("_")
            if norm_key:
                info_fields[norm_key] = value_text

    # Social & source URLs: exact `#socialicons a.proficon[href]`
    external_ids: list[ExternalIdRef] = [
        ExternalIdRef(
            provider="babepedia_slug",
            external_id=slug,
            url=profile_url,
            metadata={"source": "babepedia"},
        )
    ]
    seen_ext: set[tuple[str, str]] = {("babepedia_slug", slug.lower())}
    source_urls: list[str] = []
    seen_source_urls: set[str] = set()

    def _add_ext(provider_name: str, ext_id: str, url: str | None) -> None:
        clean_id = ext_id.strip()
        if not clean_id:
            return
        pair = (provider_name.lower(), clean_id.lower())
        if pair not in seen_ext:
            seen_ext.add(pair)
            external_ids.append(
                ExternalIdRef(provider=provider_name.lower(), external_id=clean_id, url=url)
            )

    def _add_source_url(url: str | None) -> None:
        if url and url not in seen_source_urls:
            seen_source_urls.add(url)
            source_urls.append(url)

    for anchor in soup.select("#socialicons a.proficon[href]"):
        raw_href = str(anchor.get("href") or "").strip()
        if not raw_href or _is_ignored_affiliate(raw_href):
            continue
        classes = [c.lower() for c in (anchor.get("class") or [])]
        matched_class = next((c for c in classes if c in _SOCIAL_CLASS_MAP), None)
        if not matched_class:
            continue

        ext_provider, include_download = _SOCIAL_CLASS_MAP[matched_class]
        resolved_href = _normalize_url(raw_href)
        if not resolved_href:
            continue

        # Normalize Babepedia's internal /onlyfans/<handle> redirect to canonical onlyfans.com URL
        if matched_class == "onlyfans":
            parsed_of = urlparse(resolved_href)
            if "babepedia.com" in parsed_of.netloc.lower() and parsed_of.path.lower().startswith("/onlyfans/"):
                handle = parsed_of.path.split("/onlyfans/", 1)[1].strip("/")
                if handle:
                    resolved_href = f"https://onlyfans.com/{handle}"

        handle = _extract_handle(resolved_href, ext_provider)
        _add_ext(ext_provider, handle, resolved_href)
        if include_download:
            _add_source_url(resolved_href)

    # External outlinks table: exact `.linkstable a.outlink[href]`
    outlinks: list[str] = []
    for anchor in soup.select(".linkstable a.outlink[href]"):
        raw_href = str(anchor.get("href") or "").strip()
        if not raw_href or _is_ignored_affiliate(raw_href):
            continue
        resolved = _normalize_url(raw_href)
        if not resolved:
            continue
        outlinks.append(resolved)
        host = urlparse(resolved).netloc.lower().removeprefix("www.")
        if host == "boobpedia.com":
            _add_ext("boobpedia_slug", _extract_handle(resolved, "boobpedia_slug"), resolved)
        elif host == "iafd.com":
            _add_ext("iafd", _extract_handle(resolved, "iafd"), resolved)
        elif host == "en.wikipedia.org":
            _add_ext("wikipedia", _extract_handle(resolved, "wikipedia"), resolved)

    # Full gallery image URLs (primary portrait, alternate profile portraits, and user-uploaded galleries)
    _, full_gallery_urls = extract_profile_gallery_urls(html, final_url=final_url, _soup=soup)
    gallery_page_urls = extract_profile_gallery_page_urls(html, expected_slug=slug, _soup=soup)
    gallery_previews = full_gallery_urls[:12]

    # Rating & rank metadata (optional)
    rating_el = soup.select_one("#rating-boxes .rating-global strong")
    rank_el = soup.select_one("#rating-boxes .rating-rank")

    raw_metadata: dict[str, Any] = {
        "babepedia_url": profile_url,
        "info": info_fields,
        "outlinks": outlinks,
        "gallery_portraits": gallery_previews[:6],
        "gallery_count": len(full_gallery_urls),
        "gallery_pages": gallery_page_urls,
    }
    if rating_el is not None:
        raw_metadata["rating"] = rating_el.get_text(" ", strip=True)
    if rank_el is not None:
        raw_metadata["rank"] = re.sub(r"\s+", " ", rank_el.get_text(" ", strip=True))

    return ProviderProfile(
        provider="babepedia",
        category="models",
        external_id=slug,
        display_name=display_name,
        aliases=aliases,
        bio=bio,
        birthdate=birthdate,
        country=country,
        avatar_url=avatar_url,
        cover_url=cover_url,
        external_ids=external_ids,
        source_urls=source_urls,
        raw_metadata=raw_metadata,
    )


_EXCLUDED_ANCESTOR_TAGS = frozenset({"aside", "nav", "header", "footer"})
_EXCLUDED_ANCESTOR_IDS = frozenset({
    "morelikethumbs",
    "morelikesection",
    "recentlyviewed",
    "recentlyviewedthumbs",
    "top25",
    "mostviewed",
    "sidebar",
})
_NAME_PARTICLES = frozenset({"de", "del", "la", "le", "van", "von", "di", "da", "du", "dos", "das"})


def _is_excluded_thumbshot(node: Any, *, exclude_more_like: bool = True) -> bool:
    """Skip menu dropdown thumbs, sidebar charts, recently-viewed widgets, and 'More Like' blocks."""
    classes = {str(c).lower() for c in (node.get("class") or [])}
    if "menuthumb" in classes:
        return True

    cur = getattr(node, "parent", None)
    while cur is not None:
        tag = str(getattr(cur, "name", None) or getattr(cur, "tag", None) or "").lower()
        if tag in _EXCLUDED_ANCESTOR_TAGS:
            return True
        if exclude_more_like and hasattr(cur, "get"):
            cid = str(cur.get("id") or "").lower()
            if cid in _EXCLUDED_ANCESTOR_IDS:
                return True
        cur = getattr(cur, "parent", None)
    return False


_BABEPEDIA_IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"})


def _is_valid_babepedia_gallery_image(url: str) -> bool:
    """Validate that an extracted gallery URL points to a full-resolution image hosted on babepedia.com."""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("https", "http"):
        return False
    host = (parsed.hostname or "").lower()
    if host != "babepedia.com" and not host.endswith(".babepedia.com"):
        return False
    path_lower = unquote(parsed.path).lower()
    if not any(path_lower.endswith(ext) for ext in _BABEPEDIA_IMAGE_EXTS):
        return False
    # Exclude UI icons, touch icons, banners, and thumbnail directories (/galleries-thumbs/, _thumb)
    if any(
        seg in path_lower
        for seg in (
            "/images/",
            "/icons/",
            "/flags/",
            "/logos/",
            "/galleries-thumbs/",
            "apple-touch-icon",
            "touch-icon-",
            "favicon",
        )
    ):
        return False
    stem = path_lower.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    if "_thumb" in stem:
        return False
    return True


def extract_profile_gallery_page_urls(
    html: str,
    *,
    expected_slug: str | None = None,
    _soup: Any = None,
) -> list[str]:
    """
    Extract sub-gallery page URLs (e.g. 'https://www.babepedia.com/gallery/Sydney_Sweeney/387656')
    from the model's 'Galleries' section on a Babepedia /babe/<Slug> profile page.
    Strictly ignores sidebar/nav/related-model blocks and non-matching model slugs.
    """
    soup = _soup if _soup is not None else _make_soup(html)
    container = soup.select_one("main#content") or soup
    norm_expected = unquote(expected_slug).strip().lower() if expected_slug else None

    gallery_pages: list[str] = []
    seen: set[str] = set()

    for anchor in container.select('a[href^="/gallery/"], a[href*="babepedia.com/gallery/"]'):
        if _is_excluded_thumbshot(anchor, exclude_more_like=True):
            continue
        normalized = _normalize_url(str(anchor.get("href") or ""))
        if not normalized:
            continue
        parsed = urlparse(normalized)
        host = (parsed.hostname or "").lower()
        if host != "babepedia.com" and not host.endswith(".babepedia.com"):
            continue
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) < 3 or parts[0].lower() != "gallery":
            continue
        slug_part = unquote(parts[1]).strip().lower()
        if norm_expected and slug_part != norm_expected:
            continue
        key = normalized.rstrip("/").lower()
        if key not in seen:
            seen.add(key)
            gallery_pages.append(normalized)

    return gallery_pages


_GALLERY_SOURCE_LABEL_RE = re.compile(
    r"(?i)\b(?:source|site|website|studio|magazine|publication|published\s+by|courtesy\s+of|credit|from)\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9&'.\- ]{1,55})"
)
_GALLERY_ISO_DATE_RE = re.compile(r"\b((?:19|20)\d{2})-(\d{2})-(\d{2})\b")
_GALLERY_MONTH_YEAR_RE = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\s+((?:19|20)\d{2})\b",
    re.IGNORECASE,
)
_GALLERY_SOURCE_NOISE = frozenset({
    "babepedia",
    "babepedia.com",
    "gallery",
    "galleries",
    "photo",
    "photos",
    "pics",
    "pictures",
    "images",
    "unknown",
    "none",
    "n/a",
    "na",
    "more",
    "home",
    "next",
    "previous",
    "prev",
    "back",
    "view",
    "download",
    "featuring",
    "various",
    "user uploads",
    "user-uploads",
})


def _clean_babepedia_gallery_source(raw: str | None, person_name: str | None = None) -> str | None:
    if not raw:
        return None
    text = re.sub(r"\s+", " ", raw).strip(" -–—|:;,./()[]\"'")
    # Stop before common trailing metadata separators (e.g. "Playboy - 16 photos" or "Playboy | Added 2021")
    text = re.split(r"\s*(?:\||—|–|\b(?:added|posted|updated|featuring|photos?|pics?|images?)\b)\s*", text, maxsplit=1, flags=re.IGNORECASE)[0]
    text = text.strip(" -–—|:;,./()[]\"'")
    text = re.sub(r"(?i)\.(?:com|net|org|tv|co\.uk)$", "", text).strip()
    if len(text) < 2 or len(text) > 60:
        return None
    low = text.lower()
    if low in _GALLERY_SOURCE_NOISE:
        return None
    if person_name and low == person_name.strip().lower():
        return None
    # Reject bare dates/numbers
    if re.fullmatch(r"[\d\W]+", text):
        return None
    return text


def _extract_gallery_date_hint(text: str | None) -> str | None:
    if not text:
        return None
    iso = _GALLERY_ISO_DATE_RE.search(text)
    if iso:
        y, mo, d = int(iso.group(1)), int(iso.group(2)), int(iso.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mo:02d}-{d:02d}T00:00:00Z"
    my = _GALLERY_MONTH_YEAR_RE.search(text)
    if my:
        mo_num = _MONTH_MAP.get(my.group(1).lower())
        y_num = int(my.group(2))
        if mo_num:
            return f"{y_num:04d}-{mo_num:02d}-01T00:00:00Z"
    return None


def extract_gallery_page_details(
    html: str,
    *,
    final_url: str | None = None,
) -> dict[str, Any]:
    """
    Parse a Babepedia sub-gallery page (/gallery/<Slug>/<id>) and return structured details:
      - person_name: str | None
      - gallery_title: str | None
      - gallery_source: str | None (explicit publication/studio/site credit such as 'Playboy')
      - gallery_date: str | None (ISO-8601 UTC date hint if present)
      - image_urls: list[str]
      - next_pages: list[str]
    """
    soup = _make_soup(html)
    gallery_box = soup.select_one("#gallery") or soup.select_one("main#content") or soup

    title_el = gallery_box.select_one("h1")
    gallery_title = (
        re.sub(r"\s+", " ", title_el.get_text(" ", strip=True)).strip()
        if title_el is not None
        else None
    ) or None

    person_name: str | None = None
    featuring_link = gallery_box.select_one('h2.featuring a[href^="/babe/"]')
    if featuring_link is not None:
        person_name = re.sub(r"\s+", " ", featuring_link.get_text(" ", strip=True)).strip() or None
    if not person_name and final_url:
        parts = [p for p in urlparse(final_url).path.split("/") if p]
        if len(parts) >= 2 and parts[0].lower() == "gallery":
            person_name = unquote(parts[1]).replace("_", " ").strip() or None

    # Extract explicit gallery source / publication / studio credit if present on the gallery page
    gallery_source: str | None = None
    source_link_selectors = (
        'a[href^="/site/"]',
        'a[href^="/sites/"]',
        'a[href^="/website/"]',
        'a[href^="/websites/"]',
        'a[href^="/studio/"]',
        'a[href^="/studios/"]',
        'a[href^="/magazine/"]',
        'a[href^="/magazines/"]',
        'a[href^="/source/"]',
        'a[href^="/galleries/site/"]',
        ".gallerysource a",
        ".gallery-source a",
        ".source a",
        "a.source",
        "h2.source a",
        "h3.source a",
        ".galleryinfo a",
    )
    for sel in source_link_selectors:
        for anchor in gallery_box.select(sel):
            if _is_excluded_thumbshot(anchor, exclude_more_like=True):
                continue
            href = str(anchor.get("href") or "").strip().lower()
            if href.startswith(("/babe/", "/gallery/", "/pics/", "/galleries/")):
                continue
            cand = _clean_babepedia_gallery_source(anchor.get_text(" ", strip=True), person_name)
            if cand:
                gallery_source = cand
                break
        if gallery_source:
            break

    if not gallery_source:
        for sel in (
            ".gallerysource",
            ".gallery-source",
            ".source",
            ".galleryinfo",
            ".gallery-meta",
            ".gallerydetails",
            "h2",
            "h3",
            "p",
            "span",
        ):
            for el in gallery_box.select(sel):
                if _is_excluded_thumbshot(el, exclude_more_like=True):
                    continue
                txt = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
                if not txt or len(txt) > 220:
                    continue
                m = _GALLERY_SOURCE_LABEL_RE.search(txt)
                if m:
                    cand = _clean_babepedia_gallery_source(m.group(1), person_name)
                    if cand:
                        gallery_source = cand
                        break
            if gallery_source:
                break

    # Extract optional date hint from <time> or gallery metadata/title
    gallery_date: str | None = None
    time_el = gallery_box.select_one("time[datetime]")
    if time_el is not None:
        gallery_date = _extract_gallery_date_hint(str(time_el.get("datetime") or ""))
    if not gallery_date:
        for sel in (".galleryinfo", ".gallery-meta", ".gallerydetails", "h1", "h2", "p"):
            el = gallery_box.select_one(sel)
            if el is not None:
                gallery_date = _extract_gallery_date_hint(el.get_text(" ", strip=True))
                if gallery_date:
                    break

    image_urls: list[str] = []
    seen_imgs: set[str] = set()
    for selector in (
        "#gallery a.img[href]",
        '#gallery a[rel="gallery"][href]',
        'main#content a[href^="/galleries/"]',
        'a[href^="/galleries/"]',
    ):
        for anchor in soup.select(selector):
            if _is_excluded_thumbshot(anchor, exclude_more_like=True):
                continue
            classes = {str(c).lower() for c in (anchor.get("class") or [])}
            if "noimg" in classes or "noimgnew" in classes:
                continue
            normalized = _normalize_url(str(anchor.get("href") or ""))
            if not normalized or not _is_valid_babepedia_gallery_image(normalized):
                continue
            key = normalized.lower()
            if key not in seen_imgs:
                seen_imgs.add(key)
                image_urls.append(normalized)

    # Extract any multi-page pagination links belonging to this exact gallery (/gallery/<Slug>/<id>/...)
    next_pages: list[str] = []
    seen_pages: set[str] = set()
    base_prefix: str | None = None
    if final_url:
        f_parts = [p for p in urlparse(final_url).path.split("/") if p]
        if len(f_parts) >= 3 and f_parts[0].lower() == "gallery":
            base_prefix = f"/gallery/{unquote(f_parts[1]).lower()}/{f_parts[2].lower()}"
        seen_pages.add(final_url.rstrip("/").lower())

    for nav_a in gallery_box.select('.gallerynavigation a[href^="/gallery/"]'):
        normalized = _normalize_url(str(nav_a.get("href") or ""))
        if not normalized:
            continue
        parsed = urlparse(normalized)
        host = (parsed.hostname or "").lower()
        if host != "babepedia.com" and not host.endswith(".babepedia.com"):
            continue
        p_lower = unquote(parsed.path).rstrip("/").lower()
        if base_prefix and not p_lower.startswith(base_prefix):
            continue
        key = normalized.rstrip("/").lower()
        if key not in seen_pages:
            seen_pages.add(key)
            next_pages.append(normalized)

    return {
        "person_name": person_name,
        "gallery_title": gallery_title,
        "gallery_source": gallery_source,
        "gallery_date": gallery_date,
        "image_urls": image_urls,
        "next_pages": next_pages,
    }


def extract_gallery_page_images(
    html: str,
    *,
    final_url: str | None = None,
) -> tuple[str | None, str | None, list[str], list[str]]:
    """
    Parse a Babepedia sub-gallery page (/gallery/<Slug>/<id>) and return:
      (person_name, gallery_title, full_res_image_urls, pagination_page_urls)
    """
    details = extract_gallery_page_details(html, final_url=final_url)
    return (
        details["person_name"],
        details["gallery_title"],
        details["image_urls"],
        details["next_pages"],
    )


def extract_profile_gallery_urls(
    html: str,
    *,
    final_url: str | None = None,
    _soup: Any = None,
) -> tuple[str | None, list[str]]:
    """
    Extract (display_name, ordered_full_res_image_urls) from a Babepedia /babe/<Slug> HTML page.
    Covers:
      - Primary profile portrait (#profimg a.img[href])
      - Alternate profile portraits (#profselect a.img[href])
      - User-uploaded gallery photos (.gallery.useruploads2 a[href], .useruploads2 a[href], a[rel="gallery"][href])
    Strictly excludes placeholder links (.noimg/.noimgnew), related models (#morelikethumbs),
    recently viewed widgets, sidebar charts, and _thumb thumbnails.
    """
    soup = _soup if _soup is not None else _make_soup(html)
    name_el = soup.select_one("h1#babename")
    display_name = (
        re.sub(r"\s+", " ", name_el.get_text(" ", strip=True)).strip()
        if name_el is not None
        else None
    )
    if display_name == "":
        display_name = None

    urls: list[str] = []
    seen: set[str] = set()

    def _add(raw_href: str | None, *, allow_thumb_fallback: bool = False) -> None:
        normalized = _normalize_url(raw_href)
        if not normalized:
            return
        if not allow_thumb_fallback and not _is_valid_babepedia_gallery_image(normalized):
            return
        if allow_thumb_fallback:
            parsed = urlparse(normalized)
            host = (parsed.hostname or "").lower()
            if host != "babepedia.com" and not host.endswith(".babepedia.com"):
                return
        key = normalized.lower()
        if key not in seen:
            seen.add(key)
            urls.append(normalized)

    selectors = (
        "#profimg a.img[href]",
        "#profselect a.img[href]",
        ".gallery.useruploads2 a[href]",
        ".useruploads2 a[href]",
        'a[rel="gallery"][href]',
    )
    for selector in selectors:
        for anchor in soup.select(selector):
            if _is_excluded_thumbshot(anchor, exclude_more_like=True):
                continue
            classes = {str(c).lower() for c in (anchor.get("class") or [])}
            if "noimg" in classes or "noimgnew" in classes:
                continue
            _add(str(anchor.get("href") or ""))

    if not urls:
        og_img = soup.select_one('meta[property="og:image"][content]')
        if og_img is not None:
            _add(str(og_img.get("content") or ""), allow_thumb_fallback=True)
        prof_thumb = soup.select_one("#profimg img.thumbnail")
        if prof_thumb is not None:
            _add(
                str(prof_thumb.get("src") or prof_thumb.get("data-src") or ""),
                allow_thumb_fallback=True,
            )

    return display_name, urls


def _profile_to_search_result(profile: ProviderProfile) -> ProviderSearchResult:
    professions = str((profile.raw_metadata.get("info") or {}).get("professions") or "")
    summary_parts = [p for p in [profile.country, professions] if p]
    return ProviderSearchResult(
        provider="babepedia",
        category="models",
        external_id=profile.external_id,
        display_name=profile.display_name,
        aliases=list(profile.aliases),
        thumbnail_url=profile.avatar_url,
        country=profile.country,
        summary=" · ".join(summary_parts)[:120] or "Babepedia Profile",
        url=f"{BABEPEDIA_BASE_URL}/babe/{quote(profile.external_id, safe='_-')}",
        source_urls=list(profile.source_urls),
        gender="female",
        birthdate=profile.birthdate,
        age=compute_age_from_birthdate(profile.birthdate) if profile.birthdate else None,
    )


def _build_candidate_babepedia_slugs(query: str) -> list[str]:
    """Generate likely canonical Babepedia /babe/<Slug> candidates for a name query (e.g. 'Pamela_Anderson')."""
    cleaned = re.sub(r"\s+", " ", (query or "").strip())
    if not cleaned or len(cleaned) > 80:
        return []
    if not re.fullmatch(r"[A-Za-z0-9 .'\-_]+", cleaned):
        return []

    words = [w for w in re.split(r"[\s_]+", cleaned) if w]
    if not words or len(words) > 5:
        return []

    candidates: list[str] = []

    def _add(slug: str) -> None:
        if slug and slug not in candidates:
            candidates.append(slug)

    # Smart title-case keeping surname particles lowercase when middle words (e.g. "Ana_de_Armas")
    smart_parts: list[str] = []
    for idx, w in enumerate(words):
        if idx > 0 and idx < len(words) - 1 and w.lower() in _NAME_PARTICLES:
            smart_parts.append(w.lower())
        elif any(ch.isupper() for ch in w[1:]):
            # Preserve intentional camelCase / McDonald / HotBlockChain
            smart_parts.append(w[0].upper() + w[1:])
        else:
            smart_parts.append(w[:1].upper() + w[1:].lower())
    _add("_".join(smart_parts))

    # Strict Title_Case fallback (e.g. "Pamela_Anderson" or "Ana_De_Armas")
    strict_title = "_".join(w[:1].upper() + w[1:].lower() for w in words)
    _add(strict_title)

    # Exact user-provided casing if mixed case
    raw_joined = "_".join(words)
    if raw_joined != raw_joined.lower():
        _add(raw_joined)

    return candidates[:2]


def _parse_thumbshots(container: Any, *, exclude_more_like: bool = True) -> list[ProviderSearchResult]:
    """Extract Babepedia cards from `.thumbshot` and `.thumbshotsmall` blocks."""
    results: list[ProviderSearchResult] = []
    seen_slugs: set[str] = set()

    for card in container.select(".thumbshot, .thumbshotsmall"):
        if _is_excluded_thumbshot(card, exclude_more_like=exclude_more_like):
            continue

        link = card.select_one('a[href^="/babe/"]') or card.select_one("a[href]")
        if link is None:
            continue
        slug = _extract_slug_from_href(str(link.get("href") or ""))
        if not slug or slug.lower() in seen_slugs:
            continue

        text_link = card.select_one(".thumbtext a, .thumbtextsmall a")
        img = card.select_one("img")

        display_name = ""
        if text_link is not None:
            display_name = re.sub(r"\s+", " ", text_link.get_text(" ", strip=True)).strip()
        if not display_name and img is not None:
            display_name = str(img.get("alt") or "").strip()
        if not display_name:
            display_name = slug.replace("_", " ")

        thumb_url: str | None = None
        if img is not None:
            raw_src = str(img.get("data-src") or img.get("src") or "").strip()
            thumb_url = _normalize_url(raw_src)

        seen_slugs.add(slug.lower())
        results.append(
            ProviderSearchResult(
                provider="babepedia",
                category="models",
                external_id=slug,
                display_name=display_name,
                thumbnail_url=thumb_url,
                summary="Babepedia Model Directory",
                url=f"{BABEPEDIA_BASE_URL}/babe/{quote(slug, safe='_-')}",
            )
        )

    return results


def _parse_ranked_list(soup: Any, selector: str, summary_prefix: str) -> list[ProviderSearchResult]:
    """Parse Babepedia ranked sidebar/top lists (`#top25 ol.lists li a[href^="/babe/"]`)."""
    results: list[ProviderSearchResult] = []
    seen_slugs: set[str] = set()

    for rank, anchor in enumerate(soup.select(selector), start=1):
        slug = _extract_slug_from_href(str(anchor.get("href") or ""))
        if not slug or slug.lower() in seen_slugs:
            continue
        display_name = re.sub(r"\s+", " ", anchor.get_text(" ", strip=True)).strip() or slug.replace("_", " ")

        thumb_url: str | None = None
        onmouseover = str(anchor.get("onmouseover") or "")
        m = _SHOWTHUMBS_RE.search(onmouseover)
        if m:
            first_thumb = m.group(1).split(",")[0].strip()
            if first_thumb:
                thumb_url = _normalize_url(f"/{first_thumb.lstrip('/')}")

        seen_slugs.add(slug.lower())
        results.append(
            ProviderSearchResult(
                provider="babepedia",
                category="models",
                external_id=slug,
                display_name=display_name,
                thumbnail_url=thumb_url,
                summary=f"{summary_prefix} #{rank}",
                url=f"{BABEPEDIA_BASE_URL}/babe/{quote(slug, safe='_-')}",
            )
        )

    return results


def parse_search_html(
    html: str,
    *,
    final_url: str | None = None,
    limit: int = 20,
) -> list[ProviderSearchResult]:
    """
    Parse Babepedia `/search/?search_term_string=<q>` HTML.
    Handles both an exact-match redirect to `/babe/<Slug>` and a search results grid.
    """
    soup = _make_soup(html)

    # Case 1: Babepedia redirected an exact search match directly to a profile page
    if soup.select_one("h1#babename") is not None:
        profile = parse_profile_html(html, final_url=final_url)
        if profile is not None:
            return [_profile_to_search_result(profile)]

    # Case 2: Search listing scoped strictly to `main#content` (never sidebar/nav/menu blocks)
    main_container = soup.select_one("main#content") or soup
    cards = _parse_thumbshots(main_container, exclude_more_like=True)
    return cards[: max(1, limit)]


def parse_trending_html(
    html: str,
    *,
    page: int = 1,
    per_page: int = 24,
) -> list[ProviderSearchResult]:
    """
    Parse Babepedia trending/top charts (`/top100`, `/mostviewed100`, or homepage ranked lists).
    """
    soup = _make_soup(html)
    main_container = soup.select_one("main#content") or soup

    cards = _parse_thumbshots(main_container, exclude_more_like=True)
    if cards:
        for idx, card in enumerate(cards, start=1):
            card.summary = f"Babepedia Top 100 · #{idx}"
    else:
        # Fallback if fetched page is a Babepedia page carrying the Top 25 / Most Viewed ranked lists
        cards = _parse_ranked_list(
            soup,
            '#top25 ol.lists li a[href^="/babe/"]',
            "Babes Top 25",
        )
        if not cards:
            cards = _parse_ranked_list(
                soup,
                '#mostviewed ol.lists li a[href^="/babe/"]',
                "Most Viewed",
            )

    safe_page = max(1, page)
    start = (safe_page - 1) * per_page
    end = start + per_page
    return cards[start:end]


# ---------------------------------------------------------------------------
# BabepediaProvider (MetadataProvider implementation with rate limiter + disk cache)
# ---------------------------------------------------------------------------


class BabepediaProvider(MetadataProvider):
    """
    Babepedia metadata provider bridging mainstream models, glamour models, and adult performers.
    Uses httpx + BeautifulSoup4 with polite per-request throttling and disk caching in
    `/config/cache/providers/babepedia/` so Babepedia is never hammered.
    """

    provider_key = "babepedia"
    display_name = "Babepedia (Models & Glamour)"
    category = "models"
    supports_trending = True

    def __init__(
        self,
        config_store: ProviderConfigStore,
        *,
        cache_dir: Path | None = None,
        request_fn: AsyncHtmlRequestFn | None = None,
        monotonic_fn: Callable[[], float] | None = None,
        sleep_fn: Callable[[float], Coroutine[Any, Any, None]] | None = None,
    ) -> None:
        self._config = config_store
        self._cache_root = (
            (cache_dir / "babepedia").resolve()
            if cache_dir is not None
            else (config_store.config_path.parent / "cache" / "providers" / "babepedia").resolve()
        )
        self._request_fn = request_fn
        self._monotonic = monotonic_fn or time.monotonic
        self._sleep = sleep_fn or asyncio.sleep
        self._rate_lock = asyncio.Lock()
        self._last_request_at: float | None = None

    @property
    def cache_dir(self) -> Path:
        return self._cache_root

    def _cfg(self) -> dict[str, Any]:
        return self._config.get_internal("babepedia")

    def is_enabled(self) -> bool:
        return bool(self._cfg().get("enabled", True))

    def is_configured(self) -> bool:
        return True

    def _rate_limit_sec(self) -> float:
        raw = self._cfg().get("rate_limit_sec", 1.5)
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            return 1.5

    def _cache_ttl_sec(self) -> float:
        raw = self._cfg().get("cache_ttl_hours", 24)
        try:
            return max(60.0, float(raw) * 3600.0)
        except (TypeError, ValueError):
            return 24.0 * 3600.0

    def _cache_file_for(self, cache_key: str) -> Path:
        digest = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()
        return self._cache_root / f"{digest}.json"

    def _read_cache(self, cache_key: str) -> tuple[str, str] | None:
        path = self._cache_file_for(cache_key)
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                return None
            fetched_at = float(payload.get("fetched_at", 0.0))
            if (time.time() - fetched_at) > self._cache_ttl_sec():
                return None
            html = payload.get("html")
            final_url = payload.get("final_url")
            if isinstance(html, str) and isinstance(final_url, str):
                return html, final_url
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        return None

    def _write_cache(self, cache_key: str, *, html: str, final_url: str) -> None:
        try:
            self._cache_root.mkdir(parents=True, exist_ok=True)
            target = self._cache_file_for(cache_key)
            fd, tmp_name = tempfile.mkstemp(prefix=".bp_cache_", dir=str(self._cache_root))
            os.close(fd)
            tmp_path = Path(tmp_name)
            try:
                body = {
                    "fetched_at": time.time(),
                    "cache_key": cache_key,
                    "final_url": final_url,
                    "html": html,
                }
                tmp_path.write_text(json.dumps(body), encoding="utf-8")
                os.replace(tmp_path, target)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
        except OSError as exc:
            logger.debug("Unable to write Babepedia cache file: %s", exc)

    async def _fetch_html(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        """Fetch Babepedia HTML with local disk cache and polite rate limiting on cache misses."""
        sig = url
        if params:
            sorted_params = sorted((str(k), str(v)) for k, v in params.items())
            sig = f"{url}?{urlencode(sorted_params)}"

        cached = self._read_cache(sig)
        if cached is not None:
            return cached

        async with self._rate_lock:
            # Re-check cache after acquiring lock in case a concurrent caller just populated it
            cached_again = self._read_cache(sig)
            if cached_again is not None:
                return cached_again

            delay = self._rate_limit_sec()
            if self._last_request_at is not None and delay > 0:
                elapsed = self._monotonic() - self._last_request_at
                remaining = delay - elapsed
                if remaining > 0:
                    await self._sleep(remaining)

            headers = {
                "Referer": f"{BABEPEDIA_BASE_URL}/",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            }
            if self._request_fn is not None:
                html, final_url = await self._request_fn(url, headers, params)
            else:
                html, final_url = await request_html(url, headers=headers, params=params)

            self._last_request_at = self._monotonic()
            self._write_cache(sig, html=html, final_url=final_url)
            return html, final_url

    def _apply_cached_profile_meta(self, card: ProviderSearchResult) -> ProviderSearchResult:
        card.gender = "female"
        if card.age is None and card.external_id:
            try:
                slug = _sanitize_slug_input(card.external_id)
                profile_url = f"{BABEPEDIA_BASE_URL}/babe/{quote(slug, safe='_-')}"
                cached = self._read_cache(profile_url)
                if cached is not None:
                    prof = parse_profile_html(cached[0], requested_slug=slug, final_url=cached[1])
                    if prof and prof.birthdate:
                        card.birthdate = prof.birthdate
                        card.age = compute_age_from_birthdate(prof.birthdate)
            except Exception:
                pass
        return card

    async def _probe_direct_profile(self, query: str) -> ProviderSearchResult | None:
        """Directly check canonical /babe/<Title_Case_Slug> when Babepedia search misses or falls back."""
        for slug in _build_candidate_babepedia_slugs(query):
            try:
                profile = await self.get_profile(slug)
            except Exception:
                continue
            if profile is None:
                continue
            card = _profile_to_search_result(profile)
            if score_search_result(card, query) > 0.0:
                return card
        return None

    async def search(
        self,
        name: str,
        limit: int = 20,
        filters: DiscoverFilters | None = None,
    ) -> list[ProviderSearchResult]:
        if not self.is_enabled():
            return []
        if filters and filters.gender not in ("any", "female"):
            return []
        query = (name or "").strip()
        if not query:
            return []

        raw_cards: list[ProviderSearchResult] = []
        try:
            html, final_url = await self._fetch_html(
                BABEPEDIA_SEARCH_URL,
                params={"search_term_string": query},
            )
            raw_cards = parse_search_html(html, final_url=final_url, limit=max(limit, 24))
        except Exception as exc:
            logger.debug("Babepedia /search/ query failed for '%s': %s", query, exc)

        # Evaluate whether /search/?search_term_string=... returned genuine matches or an unrelated recent/popular fallback
        scored_initial = [(score_search_result(c, query), idx, c) for idx, c in enumerate(raw_cards)]
        max_initial_score = max((s for s, _, _ in scored_initial), default=0.0)

        cards: list[ProviderSearchResult] = []
        seen_slugs: set[str] = set()

        def _append_card(card: ProviderSearchResult) -> None:
            key = card.external_id.strip().lower()
            if not key or key in seen_slugs:
                return
            seen_slugs.add(key)
            cards.append(self._apply_cached_profile_meta(card))

        if max_initial_score > 0.0:
            # Keep genuine search matches; drop unrelated filler cards from large listing pages
            for s, _, c in sorted(scored_initial, key=lambda t: (-t[0], t[1])):
                if s > 0.0 or len(scored_initial) <= 4:
                    _append_card(c)

        # If search did not already produce an exact match (or returned unrelated/empty fallback),
        # probe canonical /babe/<Title_Case_Slug> directly so well-known profiles like Pamela_Anderson always appear.
        is_multi_word = len(query.split()) >= 2
        needs_direct_probe = (
            max_initial_score == 0.0
            or (is_multi_word and max_initial_score < 92.0)
            or (not is_multi_word and max_initial_score < 74.0)
        )
        if needs_direct_probe:
            direct_card = await self._probe_direct_profile(query)
            if direct_card is not None:
                direct_key = direct_card.external_id.strip().lower()
                cards = [c for c in cards if c.external_id.strip().lower() != direct_key]
                seen_slugs.add(direct_key)
                cards.insert(0, self._apply_cached_profile_meta(direct_card))

        # Secondary path-style search fallback (/search/<query>) if primary /search/?search_term_string= yielded no matches
        if max_initial_score == 0.0:
            try:
                path_url = f"{BABEPEDIA_SEARCH_URL}{quote(query.replace(' ', '+'), safe='+_-')}"
                alt_html, alt_final = await self._fetch_html(path_url)
                for c in parse_search_html(alt_html, final_url=alt_final, limit=max(limit, 24)):
                    if score_search_result(c, query) > 0.0:
                        _append_card(c)
            except Exception as exc:
                logger.debug("Babepedia path search fallback failed for '%s': %s", query, exc)

        # Sort final Babepedia results by relevance descending (preserving original order on ties)
        cards.sort(key=lambda c: score_search_result(c, query), reverse=True)

        if filters is not None:
            cards = [c for c in cards if filters.matches_card(c)]
        return cards[:limit]

    async def get_profile(self, external_id: str) -> ProviderProfile | None:
        if not self.is_enabled():
            return None
        slug = _sanitize_slug_input(external_id)
        url = f"{BABEPEDIA_BASE_URL}/babe/{quote(slug, safe='_-')}"
        html, final_url = await self._fetch_html(url)
        return parse_profile_html(html, requested_slug=slug, final_url=final_url)

    async def get_trending(
        self,
        page: int = 1,
        filters: DiscoverFilters | None = None,
    ) -> list[ProviderSearchResult]:
        if not self.is_enabled():
            return []
        if filters and filters.gender not in ("any", "female"):
            return []
        html, _ = await self._fetch_html(BABEPEDIA_TRENDING_URL)
        cards = [
            self._apply_cached_profile_meta(c)
            for c in parse_trending_html(html, page=page, per_page=24)
        ]
        if filters is not None:
            cards = [c for c in cards if filters.matches_card(c)]
        return cards
