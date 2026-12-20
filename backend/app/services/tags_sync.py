"""Multi-source Tags Hub synchronization pulling from Stash, sidecar metadata, and subject profiles."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.db.database import Database
from app.db.repositories import TagRepository, normalize_tag
from app.integrations.stash import StashIntegration
from app.providers.stashdb import StashDBProvider

logger = logging.getLogger("centerfold.tags_sync")

_HASHTAG_RE = re.compile(r"#([A-Za-z][A-Za-z0-9_]{1,39})")

_STASHDB_TAGS_QUERY = """
query QueryTags($input: TagQueryInput!) {
  queryTags(input: $input) {
    count
    tags {
      id
      name
      description
      aliases
      category {
        name
      }
    }
  }
}
"""


def _extract_sidecar_tags(extra: dict[str, Any]) -> list[str]:
    """Pull clean normalized tags from gallery-dl / yt-dlp sidecar metadata payloads."""
    found: list[str] = []
    # Explicit tags / categories / hashtags lists
    for key in ("tags", "categories", "hashtags"):
        raw = extra.get(key)
        if isinstance(raw, list):
            for entry in raw:
                if isinstance(entry, str) and entry.strip():
                    found.append(entry.strip().lstrip("#"))
        elif isinstance(raw, str) and raw.strip():
            for part in re.split(r"[,;]+", raw):
                if part.strip():
                    found.append(part.strip().lstrip("#"))

    # Reddit flair or subreddit name
    flair = extra.get("link_flair_text") or extra.get("flair")
    if isinstance(flair, str) and flair.strip() and len(flair.strip()) <= 40:
        found.append(flair.strip())

    # Hashtags in Instagram/Twitter/TikTok descriptions or titles
    for text_key in ("description", "caption", "title"):
        val = extra.get(text_key)
        if isinstance(val, str) and "#" in val:
            for match in _HASHTAG_RE.finditer(val):
                found.append(match.group(1).replace("_", " "))

    # Deduplicate cleanly
    cleaned: list[str] = []
    seen: set[str] = set()
    for candidate in found:
        norm = normalize_tag(candidate)
        if norm and len(norm) >= 2 and norm not in seen:
            seen.add(norm)
            cleaned.append(norm)
    return cleaned[:20]


class TagsSyncService:
    """
    Aggregates and synchronizes tags from:
      1. Stash (GraphQL findTags + matched performer tags)
      2. Media sidecars (gallery-dl/yt-dlp extra_metadata hashtags, flairs, tags arrays)
      3. Subject profiles (Babepedia professions/attributes, stored external_ids metadata)
      4. Optional StashDB tag catalog
    """

    def __init__(
        self,
        *,
        db: Database,
        tags_repo: TagRepository,
        stash: StashIntegration | None = None,
        stashdb: StashDBProvider | None = None,
    ) -> None:
        self.db = db
        self.tags_repo = tags_repo
        self.stash = stash
        self.stashdb = stashdb

    async def sync_from_stash(self, *, limit: int = 500) -> dict[str, Any]:
        if self.stash is None or not self.stash.is_enabled() or not self.stash.is_configured():
            return {
                "source": "stash",
                "ok": False,
                "imported": 0,
                "updated": 0,
                "links_added": 0,
                "message": "Stash integration is not enabled or configured.",
            }

        imported = 0
        updated = 0
        links_added = 0
        try:
            stash_tags = await self.stash.fetch_all_tags(limit=limit)
            for t in stash_tags:
                _, created = self.tags_repo.upsert_tag(
                    name=t["name"],
                    source="stash",
                    external_id=t.get("external_id"),
                    description=t.get("description") or "",
                    aliases=t.get("aliases") or [],
                    external_scene_count=int(t.get("scene_count") or 0),
                    external_performer_count=int(t.get("performer_count") or 0),
                )
                if created:
                    imported += 1
                else:
                    updated += 1

            # Also pull performer tags for any Centerfold people already linked to a stash_id
            with self.db.transaction() as conn:
                linked_people = conn.execute(
                    """
                    SELECT person_id, external_id
                    FROM person_external_ids
                    WHERE LOWER(provider) = 'stash_id'
                    LIMIT 100
                    """
                ).fetchall()

            for row in linked_people:
                person_id = int(row["person_id"])
                stash_pid = str(row["external_id"] or "").strip()
                if not stash_pid:
                    continue
                try:
                    perf_tags = await self.stash.fetch_performer_tags(stash_pid)
                except Exception:
                    continue
                for pt in perf_tags:
                    tag_id, created = self.tags_repo.upsert_tag(
                        name=pt["name"],
                        source="stash",
                        external_id=pt.get("external_id"),
                        description=pt.get("description") or "",
                        aliases=pt.get("aliases") or [],
                        external_scene_count=int(pt.get("scene_count") or 0),
                        external_performer_count=int(pt.get("performer_count") or 0),
                    )
                    if created:
                        imported += 1
                    if self.tags_repo.link_person_tag(person_id, tag_id, source="stash"):
                        links_added += 1

            return {
                "source": "stash",
                "ok": True,
                "imported": imported,
                "updated": updated,
                "links_added": links_added,
                "message": f"Synced {len(stash_tags)} tags from Stash ({imported} new, {links_added} person links).",
            }
        except Exception as exc:
            logger.warning("Stash tag sync failed: %s", exc)
            return {
                "source": "stash",
                "ok": False,
                "imported": imported,
                "updated": updated,
                "links_added": links_added,
                "message": f"Stash sync failed: {exc}",
            }

    def sync_from_sidecars_and_profiles(self) -> dict[str, Any]:
        """Extract tags from indexed media sidecar JSON payloads and subject external metadata."""
        imported = 0
        updated = 0
        links_added = 0

        # 1. Media item sidecars (`metadata_json`)
        with self.db.transaction() as conn:
            media_rows = conn.execute(
                """
                SELECT id, metadata_json
                FROM media_items
                WHERE metadata_json IS NOT NULL AND metadata_json != '{}'
                LIMIT 2000
                """
            ).fetchall()

        for row in media_rows:
            media_id = int(row["id"])
            try:
                extra = json.loads(row["metadata_json"] or "{}")
            except Exception:
                continue
            if not isinstance(extra, dict):
                continue
            for tag_name in _extract_sidecar_tags(extra):
                tag_id, created = self.tags_repo.upsert_tag(
                    name=tag_name,
                    source="sidecar",
                    category="Sidecar Metadata",
                )
                if created:
                    imported += 1
                else:
                    updated += 1
                if self.tags_repo.link_media_tag(media_id, tag_id):
                    links_added += 1

        # 2. Person external_ids metadata (Babepedia professions/attributes, provider keywords)
        with self.db.transaction() as conn:
            ext_rows = conn.execute(
                """
                SELECT person_id, provider, metadata_json
                FROM person_external_ids
                WHERE metadata_json IS NOT NULL AND metadata_json != '{}'
                LIMIT 1000
                """
            ).fetchall()

        for row in ext_rows:
            person_id = int(row["person_id"])
            provider = str(row["provider"] or "").lower()
            try:
                meta = json.loads(row["metadata_json"] or "{}")
            except Exception:
                continue
            if not isinstance(meta, dict):
                continue

            raw_candidates: list[str] = []
            info = meta.get("info") if isinstance(meta.get("info"), dict) else {}
            professions = info.get("professions") or meta.get("professions")
            if isinstance(professions, str):
                raw_candidates.extend(p.strip() for p in re.split(r"[,;/]+", professions) if p.strip())
            elif isinstance(professions, list):
                raw_candidates.extend(str(p).strip() for p in professions if str(p).strip())

            for list_key in ("tags", "keywords", "known_for_department"):
                val = meta.get(list_key)
                if isinstance(val, str) and val.strip():
                    raw_candidates.append(val.strip())
                elif isinstance(val, list):
                    raw_candidates.extend(str(x).strip() for x in val if str(x).strip())

            tag_source = "babepedia" if "babepedia" in provider else "sidecar"
            for candidate in raw_candidates[:12]:
                norm = normalize_tag(candidate)
                if not norm or len(norm) < 2:
                    continue
                tag_id, created = self.tags_repo.upsert_tag(
                    name=norm,
                    source=tag_source,
                    category="Subject Profile",
                )
                if created:
                    imported += 1
                else:
                    updated += 1
                if self.tags_repo.link_person_tag(person_id, tag_id, source=tag_source):
                    links_added += 1

        return {
            "source": "sidecar",
            "ok": True,
            "imported": imported,
            "updated": updated,
            "links_added": links_added,
            "message": f"Extracted tags from library sidecars & profiles ({imported} new, {links_added} links).",
        }

    async def sync_from_stashdb(self, *, limit: int = 100) -> dict[str, Any]:
        if self.stashdb is None or not self.stashdb.is_enabled() or not self.stashdb.is_configured():
            return {
                "source": "stashdb",
                "ok": False,
                "imported": 0,
                "updated": 0,
                "links_added": 0,
                "message": "StashDB provider is not enabled or configured.",
            }
        imported = 0
        updated = 0
        try:
            data = await self.stashdb._graphql(
                _STASHDB_TAGS_QUERY,
                {"input": {"page": 1, "per_page": max(1, min(int(limit), 200)), "sort": "NAME", "direction": "ASC"}},
            )
            tags = (data.get("queryTags") or {}).get("tags") or []
            for t in tags:
                if not isinstance(t, dict) or not t.get("name"):
                    continue
                cat_obj = t.get("category") if isinstance(t.get("category"), dict) else {}
                _, created = self.tags_repo.upsert_tag(
                    name=str(t["name"]),
                    source="stashdb",
                    external_id=str(t.get("id") or ""),
                    description=str(t.get("description") or ""),
                    aliases=[str(a) for a in (t.get("aliases") or []) if str(a).strip()],
                    category=str(cat_obj.get("name") or "") or None,
                )
                if created:
                    imported += 1
                else:
                    updated += 1
            return {
                "source": "stashdb",
                "ok": True,
                "imported": imported,
                "updated": updated,
                "links_added": 0,
                "message": f"Synced {len(tags)} tags from StashDB ({imported} new).",
            }
        except Exception as exc:
            logger.warning("StashDB tag sync failed: %s", exc)
            return {
                "source": "stashdb",
                "ok": False,
                "imported": imported,
                "updated": updated,
                "links_added": 0,
                "message": f"StashDB tag sync failed: {exc}",
            }

    async def sync_sources(self, sources: list[str] | None = None) -> dict[str, Any]:
        requested = [s.strip().lower() for s in (sources or ["stash", "sidecar", "stashdb"]) if s.strip()]
        if "all" in requested or not requested:
            requested = ["stash", "sidecar", "stashdb"]

        results: list[dict[str, Any]] = []
        if "sidecar" in requested:
            results.append(self.sync_from_sidecars_and_profiles())
        if "stash" in requested:
            results.append(await self.sync_from_stash())
        if "stashdb" in requested:
            results.append(await self.sync_from_stashdb())

        total_imported = sum(int(r.get("imported") or 0) for r in results)
        total_updated = sum(int(r.get("updated") or 0) for r in results)
        total_links = sum(int(r.get("links_added") or 0) for r in results)
        return {
            "total_imported": total_imported,
            "total_updated": total_updated,
            "total_links_added": total_links,
            "results": results,
        }
