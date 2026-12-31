"""Stash local GraphQL integration (/graphql): performer matching, stash_id caching, and scene streaming."""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Literal

from app.db.repositories import DuplicateEntityError, PeopleRepository, normalize_alias
from app.integrations.base import (
    ExternalIntegration,
    IntegrationTestResult,
    validate_integration_url,
)
from app.integrations.config_store import IntegrationsConfigStore
from app.providers._http import AsyncRequestFn, request_json

logger = logging.getLogger("centerfold.integrations.stash")

StashMediaAsset = Literal["screenshot", "preview", "stream"]
_NUMERIC_ID_RE = re.compile(r"^\d{1,12}$")

_SYSTEM_STATUS_QUERY = """
query SystemStatus {
  version {
    version
    build_time
    hash
  }
  stats {
    scene_count
    performer_count
    studio_count
  }
}
"""

_FIND_PERFORMER_BY_ID_QUERY = """
query FindPerformer($id: ID!) {
  findPerformer(id: $id) {
    id
    name
    disambiguation
    alias_list
    scene_count
    stash_ids {
      endpoint
      stash_id
    }
  }
}
"""

_FIND_PERFORMERS_BY_STASHDB_QUERY = """
query FindPerformersByStashDB($stash_id: String!) {
  findPerformers(
    filter: { per_page: 5 }
    performer_filter: {
      stash_id_endpoint: {
        stash_id: $stash_id
        modifier: EQUALS
      }
    }
  ) {
    performers {
      id
      name
      disambiguation
      alias_list
      scene_count
      stash_ids {
        endpoint
        stash_id
      }
    }
  }
}
"""

_SEARCH_PERFORMERS_QUERY = """
query SearchPerformers($q: String!) {
  findPerformers(
    filter: { q: $q, per_page: 25 }
  ) {
    performers {
      id
      name
      disambiguation
      alias_list
      scene_count
      stash_ids {
        endpoint
        stash_id
      }
    }
  }
}
"""

_FIND_PERFORMER_SCENES_QUERY = """
query FindPerformerScenes($performer_id: ID!, $page: Int!, $per_page: Int!) {
  findScenes(
    filter: { page: $page, per_page: $per_page, sort: "date", direction: DESC }
    scene_filter: {
      performers: {
        value: [$performer_id]
        modifier: INCLUDES
      }
    }
  ) {
    count
    scenes {
      id
      title
      date
      rating100
      organized
      studio {
        id
        name
      }
      files {
        path
        duration
        width
        height
        video_codec
        size
      }
      paths {
        screenshot
        preview
        stream
        webp
      }
      tags {
        id
        name
      }
    }
  }
}
"""

_FIND_ALL_TAGS_QUERY = """
query FindAllTags($per_page: Int!) {
  findTags(filter: { per_page: $per_page, sort: "scenes_count", direction: DESC }) {
    count
    tags {
      id
      name
      description
      aliases
      scene_count
      performer_count
    }
  }
}
"""

_FIND_PERFORMER_TAGS_QUERY = """
query FindPerformerTags($id: ID!) {
  findPerformer(id: $id) {
    id
    name
    tags {
      id
      name
      description
      aliases
      scene_count
      performer_count
    }
  }
}
"""


def _extract_ext_id(person: dict[str, Any], provider: str) -> str | None:
    target = provider.lower()
    for ext in person.get("external_ids") or []:
        if str(ext.get("provider") or "").lower() == target:
            val = str(ext.get("external_id") or "").strip()
            if val:
                return val
    return None


def _extract_stashdb_uuid(performer: dict[str, Any]) -> str | None:
    for item in performer.get("stash_ids") or []:
        endpoint = str(item.get("endpoint") or "").lower()
        sid = str(item.get("stash_id") or "").strip()
        if sid and ("stashdb.org" in endpoint or not endpoint):
            return sid
    for item in performer.get("stash_ids") or []:
        sid = str(item.get("stash_id") or "").strip()
        if sid:
            return sid
    return None


def _format_resolution(width: int | None, height: int | None) -> str | None:
    if not height:
        return None
    if height >= 2100:
        return "4K"
    if height >= 1400:
        return "1440p"
    if height >= 1000:
        return "1080p"
    if height >= 700:
        return "720p"
    if height >= 460:
        return "480p"
    return f"{height}p"


class StashIntegration(ExternalIntegration):
    """Connects Centerfold to a self-hosted Stash server via GraphQL (/graphql)."""

    integration_key = "stash"
    display_name = "Stash (Local Scenes)"

    def __init__(
        self,
        config_store: IntegrationsConfigStore,
        *,
        request_fn: AsyncRequestFn | None = None,
    ) -> None:
        self._config = config_store
        self._request_fn = request_fn

    def _cfg(self) -> dict[str, Any]:
        return self._config.get_internal("stash")

    def base_url(self) -> str:
        return str(self._cfg().get("url") or "").strip().rstrip("/")

    def api_key(self) -> str:
        return str(self._cfg().get("api_key") or "").strip()

    def is_enabled(self) -> bool:
        return bool(self._cfg().get("enabled", False))

    def is_configured(self) -> bool:
        return bool(self.base_url())

    async def _graphql(
        self,
        query: str,
        variables: dict[str, Any] | None = None,
        *,
        url_override: str | None = None,
        api_key_override: str | None = None,
    ) -> dict[str, Any]:
        raw_base = url_override if url_override is not None else self.base_url()
        base = validate_integration_url(raw_base, service_name="Stash")
        if not base:
            raise ValueError("Stash URL is not configured.")

        key = api_key_override.strip() if api_key_override is not None else self.api_key()
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if key:
            headers["ApiKey"] = key

        endpoint = f"{base}/graphql"
        body = {"query": query, "variables": variables or {}}

        if self._request_fn is not None:
            payload = await self._request_fn("POST", endpoint, headers, None, body)
        else:
            payload = await request_json("POST", endpoint, headers=headers, json_body=body, timeout=15.0)

        if payload.get("errors"):
            first = payload["errors"][0]
            msg = first.get("message") if isinstance(first, dict) else str(first)
            raise RuntimeError(f"Stash GraphQL error: {msg}")
        return payload.get("data") or {}

    async def test_connection(
        self,
        *,
        url_override: str | None = None,
        api_key_override: str | None = None,
    ) -> IntegrationTestResult:
        started = time.monotonic()
        try:
            data = await self._graphql(
                _SYSTEM_STATUS_QUERY,
                url_override=url_override,
                api_key_override=api_key_override,
            )
            elapsed_ms = int((time.monotonic() - started) * 1000)
            ver_obj = data.get("version") or {}
            stats = data.get("stats") or {}
            version = str(ver_obj.get("version") or "unknown")
            scenes = int(stats.get("scene_count") or 0)
            performers = int(stats.get("performer_count") or 0)
            return IntegrationTestResult(
                integration_key=self.integration_key,
                ok=True,
                message=f"Connected to Stash {version} ({scenes:,} scenes, {performers:,} performers).",
                version=version,
                latency_ms=elapsed_ms,
                details={
                    "scene_count": scenes,
                    "performer_count": performers,
                    "studio_count": int(stats.get("studio_count") or 0),
                },
            )
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            return IntegrationTestResult(
                integration_key=self.integration_key,
                ok=False,
                message=str(exc),
                latency_ms=elapsed_ms,
            )

    def _cache_matched_ids(
        self,
        person: dict[str, Any],
        performer: dict[str, Any],
        people_repo: PeopleRepository,
    ) -> bool:
        """Persist discovered stash_id (and stashdb_id if present) into person_external_ids."""
        person_id = int(person["id"])
        stash_id = str(performer.get("id") or "").strip()
        cached_now = False
        base = self.base_url()

        if stash_id and _extract_ext_id(person, "stash_id") != stash_id:
            try:
                people_repo.add_external_id(
                    person_id,
                    provider="stash_id",
                    external_id=stash_id,
                    url=f"{base}/performers/{stash_id}" if base else None,
                    metadata={"matched_name": performer.get("name")},
                )
                cached_now = True
            except (DuplicateEntityError, ValueError):
                pass

        stashdb_uuid = _extract_stashdb_uuid(performer)
        if stashdb_uuid and not _extract_ext_id(person, "stashdb_id"):
            try:
                people_repo.add_external_id(
                    person_id,
                    provider="stashdb_id",
                    external_id=stashdb_uuid,
                    url=f"https://stashdb.org/performers/{stashdb_uuid}",
                    metadata={"source": "stash_sync"},
                )
            except (DuplicateEntityError, ValueError):
                pass

        return cached_now

    async def match_performer(
        self,
        person: dict[str, Any],
        people_repo: PeopleRepository,
    ) -> tuple[dict[str, Any] | None, str | None, bool]:
        """
        Resolve a Centerfold Person to a Stash performer:
          1. Cached `stash_id` external_id
          2. `stashdb_id` external_id
          3. Case-insensitive display_name / alias fallback
        Caches matched `stash_id` in `person_external_ids` automatically.
        Returns (performer_dict, match_method, newly_cached).
        """
        if not self.is_enabled() or not self.is_configured():
            return None, None, False

        # 1. Direct cached stash_id
        existing_stash_id = _extract_ext_id(person, "stash_id")
        if existing_stash_id:
            try:
                data = await self._graphql(_FIND_PERFORMER_BY_ID_QUERY, {"id": existing_stash_id})
                perf = data.get("findPerformer")
                if isinstance(perf, dict) and perf.get("id"):
                    self._cache_matched_ids(person, perf, people_repo)
                    return perf, "stash_id", False
            except Exception as exc:
                logger.warning("Stash lookup by stash_id '%s' failed: %s", existing_stash_id, exc)

        # 2. Match via stashdb_id
        stashdb_id = _extract_ext_id(person, "stashdb_id")
        if stashdb_id:
            try:
                data = await self._graphql(_FIND_PERFORMERS_BY_STASHDB_QUERY, {"stash_id": stashdb_id})
                performers = (data.get("findPerformers") or {}).get("performers") or []
                if performers:
                    perf = performers[0]
                    cached = self._cache_matched_ids(person, perf, people_repo)
                    return perf, "stashdb_id", cached
            except Exception as exc:
                logger.warning("Stash lookup by stashdb_id '%s' failed: %s", stashdb_id, exc)

        # 3. Fallback via display_name and aliases
        candidate_names: list[str] = [str(person.get("display_name") or "").strip()]
        for alias_row in person.get("aliases") or []:
            alias_str = str(alias_row.get("alias") if isinstance(alias_row, dict) else alias_row).strip()
            if alias_str and alias_str not in candidate_names:
                candidate_names.append(alias_str)

        normalized_targets = {normalize_alias(n) for n in candidate_names if n}
        for query_name in candidate_names[:4]:
            if not query_name:
                continue
            try:
                data = await self._graphql(_SEARCH_PERFORMERS_QUERY, {"q": query_name})
                performers = (data.get("findPerformers") or {}).get("performers") or []
            except Exception as exc:
                logger.warning("Stash fallback search for '%s' failed: %s", query_name, exc)
                continue

            for perf in performers:
                perf_names = {normalize_alias(str(perf.get("name") or ""))}
                for alias in perf.get("alias_list") or []:
                    perf_names.add(normalize_alias(str(alias)))
                if normalized_targets & perf_names:
                    cached = self._cache_matched_ids(person, perf, people_repo)
                    return perf, "alias_fallback", cached

        return None, None, False

    async def get_person_scenes(
        self,
        person: dict[str, Any],
        people_repo: PeopleRepository,
        *,
        page: int = 1,
        per_page: int = 24,
    ) -> dict[str, Any]:
        """Return Stash scenes for a Centerfold Person without duplicating any media files."""
        enabled = self.is_enabled()
        configured = self.is_configured()
        base = self.base_url()

        if not enabled or not configured:
            return {
                "enabled": enabled,
                "configured": configured,
                "matched": False,
                "match_method": None,
                "stash_id_cached": False,
                "stash_performer_id": None,
                "stash_performer_name": None,
                "stash_performer_url": None,
                "total": 0,
                "page": page,
                "per_page": per_page,
                "scenes": [],
                "error": None,
            }

        try:
            performer, match_method, newly_cached = await self.match_performer(person, people_repo)
        except Exception as exc:
            return {
                "enabled": enabled,
                "configured": configured,
                "matched": False,
                "match_method": None,
                "stash_id_cached": False,
                "stash_performer_id": None,
                "stash_performer_name": None,
                "stash_performer_url": None,
                "total": 0,
                "page": page,
                "per_page": per_page,
                "scenes": [],
                "error": str(exc),
            }

        if performer is None:
            return {
                "enabled": enabled,
                "configured": configured,
                "matched": False,
                "match_method": None,
                "stash_id_cached": False,
                "stash_performer_id": None,
                "stash_performer_name": None,
                "stash_performer_url": None,
                "total": 0,
                "page": page,
                "per_page": per_page,
                "scenes": [],
                "error": None,
            }

        performer_id = str(performer["id"])
        data = await self._graphql(
            _FIND_PERFORMER_SCENES_QUERY,
            {"performer_id": performer_id, "page": max(1, page), "per_page": max(1, min(per_page, 60))},
        )
        found = data.get("findScenes") or {}
        total = int(found.get("count") or 0)
        raw_scenes = found.get("scenes") or []

        scenes: list[dict[str, Any]] = []
        for s in raw_scenes:
            sid = str(s.get("id") or "").strip()
            if not sid:
                continue
            files = s.get("files") or []
            primary_file = files[0] if files and isinstance(files[0], dict) else {}
            duration_raw = primary_file.get("duration")
            width = primary_file.get("width")
            height = primary_file.get("height")
            studio = s.get("studio") or {}
            studio_name = str(studio.get("name") or "").strip() or None
            paths = s.get("paths") or {}

            title = str(s.get("title") or "").strip()
            if not title and primary_file.get("path"):
                title = str(primary_file["path"]).rsplit("/", 1)[-1]
            if not title:
                title = f"Scene #{sid}"

            scenes.append(
                {
                    "id": sid,
                    "title": title,
                    "date": s.get("date") or None,
                    "duration_sec": round(float(duration_raw), 2) if duration_raw is not None else None,
                    "width": int(width) if width else None,
                    "height": int(height) if height else None,
                    "resolution": _format_resolution(
                        int(width) if width else None,
                        int(height) if height else None,
                    ),
                    "studio_name": studio_name,
                    "source_name": studio_name or "Gallery",
                    "rating100": s.get("rating100"),
                    "organized": bool(s.get("organized", False)),
                    "tags": [
                        str(t.get("name"))
                        for t in (s.get("tags") or [])
                        if isinstance(t, dict) and t.get("name")
                    ][:12],
                    "screenshot_url": f"/api/v1/integrations/stash/media/{sid}/screenshot"
                    if paths.get("screenshot")
                    else None,
                    "preview_url": f"/api/v1/integrations/stash/media/{sid}/preview"
                    if paths.get("preview")
                    else None,
                    "stream_url": f"/api/v1/integrations/stash/media/{sid}/stream"
                    if paths.get("stream")
                    else None,
                    "stash_url": f"{base}/scenes/{sid}" if base else None,
                }
            )

        return {
            "enabled": enabled,
            "configured": configured,
            "matched": True,
            "match_method": match_method,
            "stash_id_cached": newly_cached,
            "stash_performer_id": performer_id,
            "stash_performer_name": str(performer.get("name") or person.get("display_name")),
            "stash_performer_url": f"{base}/performers/{performer_id}" if base else None,
            "total": total,
            "page": page,
            "per_page": per_page,
            "scenes": scenes,
            "error": None,
        }

    def build_upstream_media_target(self, scene_id: str, asset: StashMediaAsset) -> tuple[str, dict[str, str]]:
        """
        Construct an allowlisted Stash media URL for server-side authenticated proxying so the
        Stash API key never needs to be exposed in browser image/video URLs.
        """
        if not self.is_enabled() or not self.is_configured():
            raise ValueError("Stash integration is not enabled or configured.")
        if not _NUMERIC_ID_RE.fullmatch(scene_id):
            raise ValueError("Invalid Stash scene identifier.")
        if asset not in ("screenshot", "preview", "stream"):
            raise ValueError("Unsupported Stash media asset type.")

        base = validate_integration_url(self.base_url(), service_name="Stash")
        headers: dict[str, str] = {}
        key = self.api_key()
        if key:
            headers["ApiKey"] = key
        return f"{base}/scene/{scene_id}/{asset}", headers

    async def fetch_all_tags(self, *, limit: int = 500) -> list[dict[str, Any]]:
        """Pull all tags (with aliases, descriptions, and scene/performer counts) from Stash via GraphQL."""
        if not self.is_enabled() or not self.is_configured():
            return []
        per_page = max(1, min(int(limit), 2000))
        data = await self._graphql(_FIND_ALL_TAGS_QUERY, {"per_page": per_page})
        block = data.get("findTags") or {}
        tags: list[dict[str, Any]] = []
        for t in block.get("tags") or []:
            if not isinstance(t, dict) or not t.get("name"):
                continue
            tags.append(
                {
                    "external_id": str(t.get("id") or ""),
                    "name": str(t["name"]).strip(),
                    "description": str(t.get("description") or "").strip(),
                    "aliases": [str(a).strip() for a in (t.get("aliases") or []) if str(a).strip()],
                    "scene_count": int(t.get("scene_count") or 0),
                    "performer_count": int(t.get("performer_count") or 0),
                }
            )
        return tags

    async def fetch_performer_tags(self, stash_performer_id: str) -> list[dict[str, Any]]:
        """Fetch tags attached to a specific Stash performer."""
        if not self.is_enabled() or not self.is_configured():
            return []
        if not _NUMERIC_ID_RE.fullmatch(str(stash_performer_id).strip()):
            return []
        data = await self._graphql(_FIND_PERFORMER_TAGS_QUERY, {"id": str(stash_performer_id).strip()})
        performer = data.get("findPerformer") or {}
        results: list[dict[str, Any]] = []
        for t in performer.get("tags") or []:
            if not isinstance(t, dict) or not t.get("name"):
                continue
            results.append(
                {
                    "external_id": str(t.get("id") or ""),
                    "name": str(t["name"]).strip(),
                    "description": str(t.get("description") or "").strip(),
                    "aliases": [str(a).strip() for a in (t.get("aliases") or []) if str(a).strip()],
                    "scene_count": int(t.get("scene_count") or 0),
                    "performer_count": int(t.get("performer_count") or 0),
                }
            )
        return results
