"""RedditVisualProvider — pulls top visual posts from configured subreddits and resolves candidate names."""

from __future__ import annotations

import asyncio
import difflib
import html
import logging
import math
import re
import time
from typing import Any
from urllib.parse import quote_plus

from app.providers._http import AsyncRequestFn, request_json
from app.providers.base import (
    DiscoverFilters,
    ExternalIdRef,
    MetadataProvider,
    ProviderProfile,
    ProviderRegistry,
    ProviderSearchResult,
)
from app.providers.config_store import ProviderConfigStore

logger = logging.getLogger("centerfold.providers.reddit")

_BRACKET_RE = re.compile(r"[\[\(\{][^\]\)\}]*[\]\)\}]")
_LEADING_NOISE_RE = re.compile(
    r"(?i)^(?:the\s+gorgeous|beautiful|stunning|classic|vintage|happy\s+birthday\s+to|actor|actress|model)\s+"
)
_SPLIT_DELIMITERS_RE = re.compile(
    r"(?i)\s*(?:[-–—|:/,]|(?:\s+(?:in|at|for|by|on|from|during|wearing|attending|poses|photographed|circa|as)\s+))"
)
_NAME_TOKENS_RE = re.compile(r"\b[A-Z][A-Za-z'\.-]+(?:\s+(?:de|la|del|van|von|di|da|le|Mc|Mac)?[A-Z][A-Za-z'\.-]+){1,2}\b")
_STOP_WORDS = frozenset({
    "Playboy", "Vogue", "Maxim", "Esquire", "Instagram", "Twitter", "Reddit",
    "Photo", "Shoot", "Editorial", "Cover", "Magazine", "Red Carpet", "Met Gala",
    "Sports Illustrated", "New York", "Los Angeles", "Cannes", "Oscars", "Hollywood",
})

_SUBREDDIT_NAME_RE = re.compile(r"^[A-Za-z0-9_]{2,32}$")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def sanitize_subreddit_name(raw: str | None) -> str | None:
    """Validate and clean a subreddit name against Reddit's strict identifier pattern."""
    if not raw:
        return None
    cleaned = raw.strip().removeprefix("/r/").removeprefix("r/").strip("/")
    if not cleaned or cleaned.lower().startswith("u_"):
        return None
    if not _SUBREDDIT_NAME_RE.fullmatch(cleaned):
        return None
    return cleaned


def build_reddit_search_fallback(name: str) -> dict[str, Any]:
    """Build a safe, canonical Reddit search fallback source URL for a subject."""
    clean_name = re.sub(r"\s+", " ", (name or "").strip())
    query_str = f'"{clean_name}"' if " " in clean_name else clean_name
    url = f"https://www.reddit.com/search/?q={quote_plus(query_str)}&sort=top&t=all"
    return {
        "name": f"Reddit Search: {clean_name}",
        "query": clean_name,
        "url": url,
    }


def _compact_alnum(value: str) -> str:
    return _NON_ALNUM_RE.sub("", (value or "").lower())


def _tokenize_name(value: str) -> list[str]:
    return [tok for tok in _NON_ALNUM_RE.split((value or "").lower()) if len(tok) >= 2]


def score_subreddit_match(
    *,
    subreddit_name: str,
    title: str = "",
    public_description: str = "",
    subscribers: int = 0,
    target_name: str,
    aliases: list[str] | None = None,
) -> tuple[float, str] | None:
    """
    Score how closely a subreddit belongs to a given person name (or alias).
    Returns (score, human_reason) or None if the subreddit is unrelated.
    """
    safe_sub = sanitize_subreddit_name(subreddit_name)
    if not safe_sub:
        return None

    sub_compact = _compact_alnum(safe_sub)
    if len(sub_compact) < 3:
        return None

    haystack = f"{title} {public_description}".lower()
    sub_bonus = min(15.0, math.log10(max(int(subscribers or 0), 1) + 1) * 3.0)

    candidates: list[tuple[str, bool]] = [(target_name.strip(), True)]
    for alias in aliases or []:
        a = (alias or "").strip()
        if a and a.lower() != target_name.strip().lower():
            candidates.append((a, False))

    best_score: float | None = None
    best_reason = ""

    for cand_text, is_primary in candidates:
        cand_compact = _compact_alnum(cand_text)
        cand_tokens = _tokenize_name(cand_text)
        if len(cand_compact) < 3:
            continue

        base: float | None = None
        reason = ""

        # 1. Exact compact name match (e.g. "Ana de Armas" -> r/AnaDeArmas)
        if sub_compact == cand_compact:
            base = 100.0 if is_primary else 86.0
            reason = "Exact name match" if is_primary else f"Exact match for alias '{cand_text}'"

        # 2. Dedicated prefix/suffix match (e.g. r/MiaKhalifaNSFW, r/RealMiaKhalifa, r/MiaKhalifaPics)
        elif (
            len(cand_compact) >= 5
            and (sub_compact.startswith(cand_compact) or sub_compact.endswith(cand_compact))
            and len(sub_compact) <= len(cand_compact) + 12
        ):
            base = 86.0 if is_primary else 74.0
            reason = "Dedicated subreddit" if is_primary else f"Matches alias '{cand_text}'"

        # 3. Multi-word person: all tokens appear inside subreddit slug (e.g. r/the_ana_de_armas)
        elif len(cand_tokens) >= 2 and all(tok in sub_compact for tok in cand_tokens):
            token_len = sum(len(tok) for tok in cand_tokens)
            if len(sub_compact) <= token_len + 12:
                base = 78.0 if is_primary else 68.0
                reason = "Close name match" if is_primary else f"Matches alias '{cand_text}'"

        # 4. High string similarity with shared distinctive token (handles typos/abbreviations)
        else:
            ratio = difflib.SequenceMatcher(None, sub_compact, cand_compact).ratio()
            distinctive_tokens = [t for t in cand_tokens if len(t) >= 4]
            shares_token = any(t in sub_compact for t in distinctive_tokens)
            mentions_full_name = cand_text.lower() in haystack and len(cand_text) >= 5

            if ratio >= 0.80 and (shares_token or len(cand_tokens) == 1):
                base = (64.0 if is_primary else 56.0) + (ratio - 0.80) * 40.0
                reason = "Close spelling match" if is_primary else f"Similar to alias '{cand_text}'"
            elif mentions_full_name and shares_token and len(sub_compact) <= len(cand_compact) + 10:
                base = 62.0 if is_primary else 54.0
                reason = "Dedicated community"

        if base is not None:
            total = round(base + sub_bonus, 2)
            if best_score is None or total > best_score:
                best_score = total
                best_reason = reason

    if best_score is None:
        return None
    return best_score, best_reason


def extract_candidate_name(post_title: str) -> str | None:
    """
    Extract a clean candidate person name from a Reddit post title.
    Examples:
      "Pamela Anderson in Playboy (December 1999)" -> "Pamela Anderson"
      "[1995] Monica Bellucci - Photoshoot by Fabrizio Ferri" -> "Monica Bellucci"
      "Ana de Armas at Cannes Film Festival" -> "Ana de Armas"
    """
    if not post_title or not post_title.strip():
        return None

    cleaned = html.unescape(post_title).strip()
    cleaned = _BRACKET_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -–—|:/,.\"'")
    cleaned = _LEADING_NOISE_RE.sub("", cleaned).strip()

    head = _SPLIT_DELIMITERS_RE.split(cleaned, maxsplit=1)[0].strip(" -–—|:/,.\"'")
    if head:
        words = head.split()
        if 2 <= len(words) <= 4 and all(len(w) <= 24 for w in words):
            candidate = " ".join(words)
            if candidate not in _STOP_WORDS and not any(ch.isdigit() for ch in candidate):
                return candidate

    match = _NAME_TOKENS_RE.search(cleaned)
    if match:
        candidate = match.group(0).strip()
        if candidate not in _STOP_WORDS:
            return candidate

    return None


def _extract_reddit_image(post: dict[str, Any]) -> str | None:
    url = str(post.get("url_overridden_by_dest") or post.get("url") or "").strip()
    lower = url.lower()
    if lower.endswith((".jpg", ".jpeg", ".png", ".webp")):
        return url

    # Check Reddit preview image
    preview = post.get("preview")
    if isinstance(preview, dict):
        images = preview.get("images")
        if isinstance(images, list) and images:
            first = images[0]
            if isinstance(first, dict):
                resolutions = first.get("resolutions") or []
                if isinstance(resolutions, list) and resolutions:
                    best = resolutions[-1]
                    if isinstance(best, dict) and isinstance(best.get("url"), str):
                        return html.unescape(best["url"])
                source = first.get("source")
                if isinstance(source, dict) and isinstance(source.get("url"), str):
                    return html.unescape(source["url"])

    # Check Reddit gallery media_metadata
    media_meta = post.get("media_metadata")
    if isinstance(media_meta, dict):
        for item in media_meta.values():
            if not isinstance(item, dict):
                continue
            src = item.get("s")
            if isinstance(src, dict) and isinstance(src.get("u"), str):
                return html.unescape(src["u"])

    thumb = str(post.get("thumbnail") or "").strip()
    if thumb.startswith(("https://", "http://")):
        return html.unescape(thumb)
    return None


class RedditVisualProvider(MetadataProvider):
    """
    Visual discovery feed pulling top weekly posts from user-configured subreddits,
    extracting candidate person names from titles, and resolving them against enabled
    metadata providers (TMDB / StashDB) when available.
    """

    provider_key = "reddit"
    display_name = "Reddit Visual Feed"
    category = "reddit"
    supports_trending = True

    def __init__(
        self,
        config_store: ProviderConfigStore,
        *,
        registry: ProviderRegistry | None = None,
        http_request: AsyncRequestFn | None = None,
    ) -> None:
        self.config_store = config_store
        self.registry = registry
        self._http_request = http_request
        # Lightweight TTL cache (name_lower -> (timestamp, resolved_result_or_None))
        self._resolve_cache: dict[str, tuple[float, ProviderSearchResult | None]] = {}
        # Remember recently fetched posts so get_profile(post_id) can construct a clean fallback
        self._post_cache: dict[str, ProviderSearchResult] = {}

    def _cfg(self) -> dict[str, Any]:
        return self.config_store.get_internal("reddit")

    def is_enabled(self) -> bool:
        return bool(self._cfg().get("enabled", True))

    def is_configured(self) -> bool:
        subs = self._cfg().get("subreddits") or []
        return len(subs) > 0

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._http_request is not None:
            return await self._http_request("GET", url, None, params, None)
        return await request_json("GET", url, params=params)

    async def _resolve_candidate(self, candidate_name: str) -> ProviderSearchResult | None:
        if self.registry is None or not candidate_name:
            return None

        key = candidate_name.strip().lower()
        now = time.monotonic()
        cached = self._resolve_cache.get(key)
        if cached is not None and (now - cached[0]) < 1800:
            return cached[1]

        results, _ = await self.registry.search_all(
            candidate_name,
            limit=2,
            exclude_keys={"reddit"},
        )
        best = results[0] if results else None
        self._resolve_cache[key] = (now, best)
        return best

    async def _build_card_from_post(self, post: dict[str, Any], subreddit: str) -> ProviderSearchResult | None:
        post_id = str(post.get("id") or "").strip()
        title = html.unescape(str(post.get("title") or "")).strip()
        if not post_id or not title or post.get("stickied"):
            return None

        image_url = _extract_reddit_image(post)
        if not image_url:
            return None

        permalink = str(post.get("permalink") or "").strip()
        post_url = f"https://www.reddit.com{permalink}" if permalink.startswith("/") else f"https://redd.it/{post_id}"

        candidate = extract_candidate_name(title)
        resolved = await self._resolve_candidate(candidate) if candidate else None

        display_name = resolved.display_name if resolved else (candidate or title[:64])
        aliases = list(resolved.aliases) if resolved else []
        country = resolved.country if resolved else None
        summary_bits = [f"r/{subreddit}"]
        if resolved:
            summary_bits.append(f"matched via {resolved.provider.upper()}")
        score = int(post.get("score") or 0)
        if score > 0:
            summary_bits.append(f"{score:,} pts")

        card = ProviderSearchResult(
            provider="reddit",
            category="reddit",
            external_id=post_id,
            display_name=display_name,
            aliases=aliases,
            thumbnail_url=image_url,
            country=country,
            summary=" · ".join(summary_bits),
            url=post_url,
            source_urls=[post_url],
            subreddit=subreddit,
            post_title=title,
            score=score,
            resolved_provider=resolved.provider if resolved else None,
            resolved_external_id=resolved.external_id if resolved else None,
            gender=resolved.gender if resolved else None,
            birthdate=resolved.birthdate if resolved else None,
            age=resolved.age if resolved else None,
            scene_count=resolved.scene_count if resolved else None,
        )
        self._post_cache[post_id] = card
        return card

    async def get_trending(
        self,
        page: int = 1,
        filters: DiscoverFilters | None = None,
    ) -> list[ProviderSearchResult]:
        cfg = self._cfg()
        subreddits: list[str] = (
            [s.strip().removeprefix("r/") for s in filters.subreddits if s.strip()]
            if (filters and filters.subreddits)
            else list(cfg.get("subreddits") or [])
        )
        timeframe = (
            str(filters.reddit_timeframe)
            if (filters and filters.reddit_timeframe)
            else str(cfg.get("timeframe") or "week")
        )
        min_upvotes = filters.min_upvotes if (filters and filters.min_upvotes is not None) else 0
        per_sub = max(2, min(int(cfg.get("posts_per_subreddit") or 10), 25))
        if not subreddits:
            return []

        fetch_limit = min(50, per_sub * max(1, int(page)))
        start_idx = (max(1, int(page)) - 1) * per_sub

        cards: list[ProviderSearchResult] = []
        for sub in subreddits[:8]:
            try:
                data = await self._get(
                    f"https://www.reddit.com/r/{sub}/top.json",
                    params={"t": timeframe, "limit": fetch_limit, "raw_json": 1},
                )
            except Exception as exc:
                logger.warning("Reddit fetch failed for r/%s: %s", sub, exc)
                continue

            children = ((data.get("data") or {}).get("children") or [])[start_idx : start_idx + per_sub]
            for child in children:
                post = child.get("data") if isinstance(child, dict) else None
                if not isinstance(post, dict):
                    continue
                if min_upvotes > 0 and int(post.get("score") or 0) < min_upvotes:
                    continue
                card = await self._build_card_from_post(post, sub)
                if card is not None:
                    if filters is None or filters.matches_card(card):
                        cards.append(card)

        cards.sort(key=lambda c: c.score or 0, reverse=True)
        return cards

    @staticmethod
    def _post_title_matches_query(title: str, query: str) -> bool:
        clean_title = _NON_ALNUM_RE.sub(" ", html.unescape(title or "").lower()).strip()
        clean_query = _NON_ALNUM_RE.sub(" ", (query or "").lower()).strip()
        if not clean_title or not clean_query:
            return False
        if clean_query in clean_title:
            return True
        q_tokens = [tok for tok in clean_query.split() if len(tok) >= 2] or clean_query.split()
        title_tokens = set(clean_title.split())
        if len(q_tokens) >= 2:
            return all(tok in title_tokens or tok in clean_title for tok in q_tokens)
        return any(tok in clean_title for tok in q_tokens)

    async def search(
        self,
        name: str,
        limit: int = 12,
        filters: DiscoverFilters | None = None,
    ) -> list[ProviderSearchResult]:
        query = (name or "").strip()
        subreddits: list[str] = (
            [s.strip().removeprefix("r/") for s in filters.subreddits if s.strip()]
            if (filters and filters.subreddits)
            else list(self._cfg().get("subreddits") or [])
        )
        timeframe = (
            str(filters.reddit_timeframe)
            if (filters and filters.reddit_timeframe)
            else "all"
        )
        min_upvotes = filters.min_upvotes if (filters and filters.min_upvotes is not None) else 0
        if not query or not subreddits:
            return []

        reddit_query = f'"{query}"' if " " in query else query
        cards: list[ProviderSearchResult] = []
        per_sub = max(2, min(limit, 8))
        for sub in subreddits[:4]:
            try:
                data = await self._get(
                    f"https://www.reddit.com/r/{sub}/search.json",
                    params={
                        "q": reddit_query,
                        "restrict_sr": "1",
                        "sort": "relevance",
                        "t": timeframe,
                        "limit": per_sub,
                        "raw_json": 1,
                    },
                )
            except Exception as exc:
                logger.warning("Reddit search failed for r/%s (%s): %s", sub, query, exc)
                continue

            for child in (data.get("data") or {}).get("children") or []:
                post = child.get("data") if isinstance(child, dict) else None
                if not isinstance(post, dict):
                    continue
                if min_upvotes > 0 and int(post.get("score") or 0) < min_upvotes:
                    continue
                raw_title = str(post.get("title") or "")
                if not self._post_title_matches_query(raw_title, query):
                    continue
                card = await self._build_card_from_post(post, sub)
                if card is not None and (filters is None or filters.matches_card(card)):
                    cards.append(card)
                if len(cards) >= limit:
                    return cards
        return cards

    async def get_profile(self, external_id: str) -> ProviderProfile | None:
        cached = self._post_cache.get(str(external_id or "").strip())
        if cached is None:
            return None

        # If this Reddit post resolved to TMDB or StashDB, delegate to that provider and append the Reddit post URL!
        if cached.resolved_provider and cached.resolved_external_id and self.registry is not None:
            resolved_provider = self.registry.get(cached.resolved_provider)
            if resolved_provider is not None:
                enriched = await resolved_provider.get_profile(cached.resolved_external_id)
                if enriched is not None:
                    if cached.url and cached.url not in enriched.source_urls:
                        enriched.source_urls = [cached.url, *enriched.source_urls]
                    if not enriched.avatar_url and cached.thumbnail_url:
                        enriched.avatar_url = cached.thumbnail_url
                    return enriched

        return ProviderProfile(
            provider="reddit",
            category="reddit",
            external_id=cached.external_id,
            display_name=cached.display_name,
            aliases=list(cached.aliases),
            bio=f"Discovered via r/{cached.subreddit}: {cached.post_title or ''}".strip(),
            country=cached.country,
            avatar_url=cached.thumbnail_url,
            cover_url=cached.thumbnail_url,
            external_ids=[
                ExternalIdRef(
                    provider="reddit_post",
                    external_id=cached.external_id,
                    url=cached.url,
                )
            ],
            source_urls=list(cached.source_urls),
            raw_metadata={"subreddit": cached.subreddit, "post_title": cached.post_title},
        )

    async def _probe_exact_subreddit(self, slug: str) -> dict[str, Any] | None:
        safe = sanitize_subreddit_name(slug)
        if not safe:
            return None
        try:
            data = await self._get(
                f"https://www.reddit.com/r/{safe}/about.json",
                params={"raw_json": 1},
            )
        except Exception:
            return None
        if not isinstance(data, dict) or data.get("kind") != "t5":
            return None
        payload = data.get("data")
        return payload if isinstance(payload, dict) else None

    async def _search_subreddits_raw(self, query: str, limit: int = 15) -> list[dict[str, Any]]:
        clean_q = (query or "").strip()
        if not clean_q:
            return []
        data = await self._get(
            "https://www.reddit.com/subreddits/search.json",
            params={
                "q": clean_q,
                "include_over_18": "on",
                "limit": max(5, min(limit, 25)),
                "sort": "relevance",
                "raw_json": 1,
            },
        )
        children = (data.get("data") or {}).get("children") or []
        out: list[dict[str, Any]] = []
        for child in children:
            if isinstance(child, dict) and isinstance(child.get("data"), dict):
                out.append(child["data"])
        return out

    async def find_subreddits_for_person(
        self,
        name: str,
        *,
        aliases: list[str] | None = None,
        max_subreddits: int = 3,
    ) -> dict[str, Any]:
        """
        Discover up to `max_subreddits` closest public subreddits matching a person's name/aliases,
        plus a canonical Reddit search fallback source URL.
        """
        clean_name = re.sub(r"\s+", " ", (name or "").strip())
        if not clean_name:
            return {
                "subreddits": [],
                "search_fallback": None,
                "warnings": [],
            }

        clean_aliases: list[str] = []
        seen_alias: set[str] = {clean_name.lower()}
        for a in aliases or []:
            val = re.sub(r"\s+", " ", (a or "").strip())
            if val and val.lower() not in seen_alias and len(val) >= 3:
                seen_alias.add(val.lower())
                clean_aliases.append(val)
            if len(clean_aliases) >= 3:
                break

        warnings: list[str] = []
        raw_subs: dict[str, dict[str, Any]] = {}

        # Build direct exact-slug probes (compact + underscored for multi-word names)
        probe_slugs: list[str] = []
        compact = _compact_alnum(clean_name)
        if compact and sanitize_subreddit_name(compact):
            probe_slugs.append(compact)
        tokens = _tokenize_name(clean_name)
        if len(tokens) >= 2:
            underscored = "_".join(tokens)
            if underscored != compact and sanitize_subreddit_name(underscored):
                probe_slugs.append(underscored)
        if clean_aliases:
            alias_compact = _compact_alnum(clean_aliases[0])
            if alias_compact and alias_compact not in probe_slugs and sanitize_subreddit_name(alias_compact):
                probe_slugs.append(alias_compact)

        # Query Reddit search + exact-slug probes concurrently
        search_queries = [clean_name]
        if clean_aliases and len(clean_aliases[0]) >= 4:
            search_queries.append(clean_aliases[0])

        search_tasks = [self._search_subreddits_raw(q, limit=15) for q in search_queries]
        probe_tasks = [self._probe_exact_subreddit(slug) for slug in probe_slugs[:3]]

        search_results = await asyncio.gather(*search_tasks, return_exceptions=True)
        probe_results = await asyncio.gather(*probe_tasks, return_exceptions=True)

        search_failed = False
        for res in search_results:
            if isinstance(res, Exception):
                search_failed = True
                logger.warning("Reddit subreddit search failed for '%s': %s", clean_name, res)
                continue
            for sub_data in res:
                safe = sanitize_subreddit_name(str(sub_data.get("display_name") or ""))
                if safe:
                    raw_subs.setdefault(safe.lower(), sub_data)

        for res in probe_results:
            if isinstance(res, Exception) or res is None:
                continue
            safe = sanitize_subreddit_name(str(res.get("display_name") or ""))
            if safe:
                raw_subs[safe.lower()] = res

        if search_failed and not raw_subs:
            warnings.append("Reddit subreddit search was temporarily unavailable; search fallback is ready.")

        scored: list[dict[str, Any]] = []
        for sub_data in raw_subs.values():
            sub_type = str(sub_data.get("subreddit_type") or "public").lower()
            if sub_type not in ("public", "restricted"):
                continue
            if sub_data.get("quarantine") is True:
                continue

            safe_name = sanitize_subreddit_name(str(sub_data.get("display_name") or ""))
            if not safe_name:
                continue

            subscribers = int(sub_data.get("subscribers") or 0)
            title = html.unescape(str(sub_data.get("title") or "")).strip()
            public_desc = html.unescape(str(sub_data.get("public_description") or "")).strip()

            scored_pair = score_subreddit_match(
                subreddit_name=safe_name,
                title=title,
                public_description=public_desc,
                subscribers=subscribers,
                target_name=clean_name,
                aliases=clean_aliases,
            )
            if scored_pair is None:
                continue

            match_score, match_reason = scored_pair
            scored.append(
                {
                    "name": safe_name,
                    "prefixed_name": f"r/{safe_name}",
                    "url": f"https://www.reddit.com/r/{safe_name}/",
                    "title": title or f"r/{safe_name}",
                    "description": public_desc[:220],
                    "subscribers": subscribers,
                    "over18": bool(sub_data.get("over18", False)),
                    "match_reason": match_reason,
                    "score": match_score,
                    "recommended": match_score >= 68.0,
                }
            )

        scored.sort(key=lambda item: (item["score"], item["subscribers"]), reverse=True)
        top_matches = scored[: max(1, min(max_subreddits, 5))]
        if top_matches and not any(m["recommended"] for m in top_matches):
            top_matches[0]["recommended"] = True

        fallback = build_reddit_search_fallback(clean_name)
        fallback["recommended"] = len(top_matches) == 0

        return {
            "subreddits": top_matches,
            "search_fallback": fallback,
            "warnings": warnings,
        }
