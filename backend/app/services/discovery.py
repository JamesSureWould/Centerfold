"""Discovery & Follow orchestration: library cross-referencing, person merge/create, portrait import, and initial downloads."""

from __future__ import annotations

import asyncio
import logging
import re
import tempfile
from pathlib import Path
from typing import Any, Callable, Coroutine
from urllib.parse import urlparse

from app.db.repositories import (
    DuplicateEntityError,
    MediaRepository,
    PeopleRepository,
    ScheduleRepository,
    normalize_alias,
)
from app.providers._http import fetch_image_bytes
from app.providers.base import (
    DiscoverFilters,
    ExternalIdRef,
    ProviderProfile,
    ProviderRegistry,
    ProviderSearchResult,
)
from app.providers.reddit import build_reddit_search_fallback, sanitize_subreddit_name
from app.services.download_profiles import DownloadProfilesStore
from app.services.downloader import InvalidDownloadUrlError, validate_download_url
from app.services.media_processor import MediaProcessor
from app.services.person_sources import detect_sources_for_person, is_safe_public_url, sync_person_download_sources
from app.services.worker import BackgroundWorker
from app.storage import StorageManager, safe_resolve, sanitize_filename, sanitize_path_segment

logger = logging.getLogger("centerfold.discovery")

PortraitFetcher = Callable[[str], Coroutine[Any, Any, tuple[bytes, str]]]

_CONTENT_TYPE_TO_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/avif": ".avif",
}

_PROVIDER_TO_EXT_KEY = {
    "tmdb": "tmdb_id",
    "stashdb": "stashdb_id",
    "babepedia": "babepedia_slug",
    "reddit": "reddit_post",
}


class DiscoveryService:
    """Coordinates Discover feeds, multi-provider search, and one-click Follow into Centerfold's library."""

    def __init__(
        self,
        *,
        registry: ProviderRegistry,
        storage: StorageManager,
        people_repo: PeopleRepository,
        media_repo: MediaRepository,
        processor: MediaProcessor,
        worker: BackgroundWorker | None = None,
        schedules_repo: ScheduleRepository | None = None,
        download_profiles: DownloadProfilesStore | None = None,
        portrait_fetcher: PortraitFetcher | None = None,
    ) -> None:
        self.registry = registry
        self.storage = storage
        self.people_repo = people_repo
        self.media_repo = media_repo
        self.processor = processor
        self.worker = worker
        self.schedules_repo = schedules_repo
        self.download_profiles = download_profiles
        self._portrait_fetcher = portrait_fetcher

    def _build_local_lookup(self) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, dict[str, Any]]]:
        """Build fast in-memory indexes of local People by (provider, external_id) and normalized name/alias."""
        ext_map: dict[tuple[str, str], dict[str, Any]] = {}
        name_map: dict[str, dict[str, Any]] = {}

        with self.people_repo.db.transaction() as conn:
            people_rows = conn.execute(
                "SELECT id, display_name, is_followed FROM people"
            ).fetchall()
            people_by_id: dict[int, dict[str, Any]] = {}
            for r in people_rows:
                info = {
                    "id": int(r["id"]),
                    "display_name": str(r["display_name"]),
                    "is_followed": bool(r["is_followed"]),
                }
                people_by_id[info["id"]] = info
                name_map[normalize_alias(info["display_name"])] = info

            for ar in conn.execute("SELECT person_id, alias_normalized FROM person_aliases").fetchall():
                pid = int(ar["person_id"])
                if pid in people_by_id:
                    name_map.setdefault(str(ar["alias_normalized"]), people_by_id[pid])

            for er in conn.execute("SELECT person_id, provider, external_id FROM person_external_ids").fetchall():
                pid = int(er["person_id"])
                if pid in people_by_id:
                    key = (str(er["provider"]).lower(), str(er["external_id"]).strip().lower())
                    ext_map[key] = people_by_id[pid]

        return ext_map, name_map

    def annotate_results(
        self,
        cards: list[ProviderSearchResult],
        *,
        hide_followed: bool = False,
    ) -> list[dict[str, Any]]:
        """Attach local library follow status to Discover cards and optionally filter out already-followed subjects."""
        ext_map, name_map = self._build_local_lookup()
        annotated: list[dict[str, Any]] = []

        for card in cards:
            matched: dict[str, Any] | None = None
            ext_key = _PROVIDER_TO_EXT_KEY.get(card.provider, card.provider)
            matched = ext_map.get((ext_key, card.external_id.strip().lower()))

            if matched is None and card.resolved_provider and card.resolved_external_id:
                res_key = _PROVIDER_TO_EXT_KEY.get(card.resolved_provider, card.resolved_provider)
                matched = ext_map.get((res_key, card.resolved_external_id.strip().lower()))

            if matched is None:
                matched = name_map.get(normalize_alias(card.display_name))

            if matched is None:
                for alias in card.aliases:
                    matched = name_map.get(normalize_alias(alias))
                    if matched is not None:
                        break

            is_followed = bool(matched and matched["is_followed"])
            if hide_followed and is_followed:
                continue

            item = card.to_dict()
            item["in_library"] = matched is not None
            item["is_followed"] = is_followed
            item["local_person_id"] = matched["id"] if matched else None
            annotated.append(item)

        return annotated

    async def get_feed(
        self,
        *,
        category: str = "all",
        page: int = 1,
        hide_followed: bool = False,
        filters: DiscoverFilters | None = None,
    ) -> dict[str, Any]:
        raw_cards, warnings = await self.registry.get_trending_feed(
            category=category,
            page=page,
            filters=filters,
        )
        items = self.annotate_results(raw_cards, hide_followed=hide_followed)
        return {
            "category": category,
            "page": page,
            "items": items,
            "total": len(items),
            "warnings": warnings,
            "providers": self.registry.list_providers(),
        }

    async def search_providers(
        self,
        *,
        query: str,
        limit: int = 12,
        provider_keys: list[str] | None = None,
        hide_followed: bool = False,
        filters: DiscoverFilters | None = None,
    ) -> dict[str, Any]:
        raw_cards, warnings = await self.registry.search_all(
            query,
            limit=limit,
            provider_keys=provider_keys,
            filters=filters,
        )
        items = self.annotate_results(raw_cards, hide_followed=hide_followed)
        return {
            "query": query,
            "items": items,
            "total": len(items),
            "warnings": warnings,
            "providers": self.registry.list_providers(),
        }

    async def preview_profile(
        self,
        *,
        provider_key: str,
        external_id: str,
        resolved_provider: str | None = None,
        resolved_external_id: str | None = None,
    ) -> dict[str, Any] | None:
        profile = await self._fetch_profile(
            provider_key=provider_key,
            external_id=external_id,
            resolved_provider=resolved_provider,
            resolved_external_id=resolved_external_id,
        )
        if profile is None:
            return None
        ext_map, name_map = self._build_local_lookup()
        matched = self._match_profile_local(profile, ext_map, name_map)
        data = profile.to_dict()
        data["in_library"] = matched is not None
        data["is_followed"] = bool(matched and matched["is_followed"])
        data["local_person_id"] = matched["id"] if matched else None
        return data

    async def _fetch_profile(
        self,
        *,
        provider_key: str,
        external_id: str,
        resolved_provider: str | None = None,
        resolved_external_id: str | None = None,
    ) -> ProviderProfile | None:
        # Prefer resolved metadata provider (e.g. TMDB/StashDB) when following a Reddit discovery card
        if resolved_provider and resolved_external_id:
            target = self.registry.get(resolved_provider)
            if target is not None and target.is_configured():
                profile = await target.get_profile(resolved_external_id)
                if profile is not None:
                    return profile

        provider = self.registry.get(provider_key)
        if provider is None:
            return None
        return await provider.get_profile(external_id)

    @staticmethod
    def _match_profile_local(
        profile: ProviderProfile,
        ext_map: dict[tuple[str, str], dict[str, Any]],
        name_map: dict[str, dict[str, Any]],
    ) -> dict[str, Any] | None:
        for ext in profile.external_ids:
            found = ext_map.get((ext.provider.lower(), ext.external_id.strip().lower()))
            if found is not None:
                return found
        found = name_map.get(normalize_alias(profile.display_name))
        if found is not None:
            return found
        for alias in profile.aliases:
            found = name_map.get(normalize_alias(alias))
            if found is not None:
                return found
        return None

    async def _import_portrait(
        self,
        *,
        person_id: int,
        person_name: str,
        avatar_url: str,
    ) -> bool:
        """Safely download portrait image into /media/People/<Name>/Gallery/Photos/, cache thumbnail, and set avatar."""
        try:
            clean_url, _ = validate_download_url(avatar_url)
        except InvalidDownloadUrlError:
            return False

        try:
            if self._portrait_fetcher is not None:
                data, content_type = await self._portrait_fetcher(clean_url)
            else:
                data, content_type = await fetch_image_bytes(clean_url)
        except Exception as exc:
            logger.warning("Portrait download failed for '%s' (%s): %s", person_name, clean_url, exc)
            return False

        if not data:
            return False

        ext = _CONTENT_TYPE_TO_EXT.get(content_type, ".jpg")
        safe_name = sanitize_path_segment(person_name, fallback="Subject")
        filename = sanitize_filename(f"Portrait {safe_name}{ext}")

        with tempfile.NamedTemporaryFile(prefix=".cf_portrait_", suffix=ext, delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)

        try:
            sha256 = self.storage.compute_sha256(tmp_path)
            existing = self.media_repo.get_by_sha256(sha256)
            if existing is not None:
                self.people_repo.set_avatar_if_missing(person_id, int(existing["id"]))
                return True

            dest_abs = self.storage.resolve_destination_path(
                person_name=person_name,
                source_name=None,
                filename=filename,
                media_kind="image",
            )
            final_abs = self.storage.atomic_move(tmp_path, dest_abs, allow_rename_on_collision=True)
            rel_path = self.storage.relative_media_path(final_abs)
            stat = final_abs.stat()

            probe = self.processor.probe(final_abs, "image")
            derivatives = self.processor.ensure_derivatives(
                file_path=final_abs,
                sha256=sha256,
                media_kind="image",
                probe=probe,
            )
            source_id = self.media_repo.get_or_create_source("Gallery", category="general")
            media_id, _ = self.media_repo.upsert_scanned_media(
                library_section="people",
                person_id=person_id,
                artist_name=None,
                source_id=source_id,
                media_type="image",
                relative_path=rel_path,
                filename=final_abs.name,
                sha256=sha256,
                file_size=int(stat.st_size),
                file_mtime=float(stat.st_mtime),
                mime_type=content_type if content_type.startswith("image/") else "image/jpeg",
                width=probe.width,
                height=probe.height,
                duration_sec=None,
                fps=None,
                thumb_rel_path=derivatives.thumb_rel_path,
                preview_rel_path=derivatives.preview_rel_path,
                classification_stage="discover_portrait",
                source_url=clean_url,
            )
            self.people_repo.set_avatar_if_missing(person_id, media_id)
            return True
        except Exception as exc:
            logger.warning("Failed to persist portrait for '%s': %s", person_name, exc)
            return False
        finally:
            tmp_path.unlink(missing_ok=True)

    async def follow_subject(
        self,
        *,
        provider: str,
        external_id: str,
        display_name: str | None = None,
        thumbnail_url: str | None = None,
        bio: str | None = None,
        country: str | None = None,
        aliases: list[str] | None = None,
        source_urls: list[str] | None = None,
        resolved_provider: str | None = None,
        resolved_external_id: str | None = None,
        queue_initial_downloads: bool = False,
    ) -> dict[str, Any]:
        """
        Full Follow workflow:
          1. Fetch rich metadata profile from the provider (or resolved provider)
          2. Create a new Person record OR merge bio, aliases, and external_ids into an existing one
          3. Ensure /media/People/<Name>/ folder exists on disk
          4. Import portrait into Gallery/Photos and set avatar_media_id if missing
          5. Optionally enqueue initial gallery-dl/yt-dlp downloads from linked social/source URLs
        """
        profile = await self._fetch_profile(
            provider_key=provider,
            external_id=external_id,
            resolved_provider=resolved_provider,
            resolved_external_id=resolved_external_id,
        )

        if profile is None:
            fallback_name = (display_name or "").strip()
            if not fallback_name:
                raise ValueError("Unable to resolve subject profile and no fallback display_name was provided.")
            ext_key = _PROVIDER_TO_EXT_KEY.get(provider.lower(), provider.lower())
            profile = ProviderProfile(
                provider=provider.lower(),
                category=(
                    "reddit"
                    if provider.lower() == "reddit"
                    else "models"
                    if provider.lower() == "babepedia"
                    else "adult"
                    if provider.lower() == "stashdb"
                    else "celebs"
                ),
                external_id=external_id,
                display_name=fallback_name,
                aliases=list(aliases or []),
                bio=(bio or "").strip(),
                country=country,
                avatar_url=thumbnail_url,
                cover_url=thumbnail_url,
                external_ids=[ExternalIdRef(provider=ext_key, external_id=external_id)],
                source_urls=list(source_urls or []),
            )
        else:
            # Merge any extra URLs (e.g. the Reddit post URL) passed alongside the follow click
            merged_urls = list(profile.source_urls)
            for u in source_urls or []:
                if u and u not in merged_urls:
                    merged_urls.append(u)
            profile.source_urls = merged_urls
            if not profile.avatar_url and thumbnail_url:
                profile.avatar_url = thumbnail_url

        ext_map, name_map = self._build_local_lookup()
        existing_match = self._match_profile_local(profile, ext_map, name_map)

        created = False
        merged = False

        if existing_match is None:
            person = self.people_repo.create_person(
                display_name=profile.display_name,
                bio=profile.bio,
                birthdate=profile.birthdate,
                country=profile.country,
                is_followed=True,
                aliases=profile.aliases,
                external_ids=[ext.to_dict() for ext in profile.external_ids],
            )
            created = True
        else:
            person_id = int(existing_match["id"])
            current = self.people_repo.get_person(person_id)
            updates: dict[str, Any] = {"is_followed": True}
            if not current.get("bio") and profile.bio:
                updates["bio"] = profile.bio
            if not current.get("birthdate") and profile.birthdate:
                updates["birthdate"] = profile.birthdate
            if not current.get("country") and profile.country:
                updates["country"] = profile.country
            person = self.people_repo.update_person(person_id, updates)

            for alias in profile.aliases:
                try:
                    person = self.people_repo.add_alias(person_id, alias)
                except (DuplicateEntityError, ValueError):
                    pass

            for ext in profile.external_ids:
                try:
                    person = self.people_repo.add_external_id(
                        person_id,
                        provider=ext.provider,
                        external_id=ext.external_id,
                        url=ext.url,
                        metadata=ext.metadata,
                    )
                except (DuplicateEntityError, ValueError):
                    pass
            merged = True

        # Always create /data/People/<Person Name>/ folder on disk
        safe_person_folder = sanitize_path_segment(person["display_name"], fallback="Unknown Person")
        person_dir = safe_resolve(self.storage.people_dir, safe_person_folder)
        person_dir.mkdir(parents=True, exist_ok=True)
        folder_rel = self.storage.relative_media_path(person_dir)

        # Download and index portrait image if person has no avatar yet
        avatar_imported = False
        if profile.avatar_url and not person.get("avatar_media_id"):
            avatar_imported = await self._import_portrait(
                person_id=int(person["id"]),
                person_name=str(person["display_name"]),
                avatar_url=profile.avatar_url,
            )
            if avatar_imported:
                person = self.people_repo.get_person(int(person["id"]))

        # Resolve matching Babepedia profile URL so Follow automatically pulls Babepedia gallery
        # in the background (using our native Babepedia downloader), even when followed via TMDB/StashDB/Reddit.
        babepedia_pull_url: str | None = None
        for ext in person.get("external_ids") or []:
            if str(ext.get("provider") or "").lower() == "babepedia_slug":
                candidate_babe = ext.get("url") or (
                    f"https://www.babepedia.com/babe/{ext.get('external_id')}"
                    if ext.get("external_id")
                    else None
                )
                babepedia_pull_url = self._validate_babepedia_url(candidate_babe)
                if babepedia_pull_url:
                    break

        if not babepedia_pull_url and self.worker is not None:
            babe_provider = self.registry.get("babepedia")
            if babe_provider is not None and babe_provider.is_enabled():
                try:
                    babe_hits = await asyncio.wait_for(
                        babe_provider.search(str(person["display_name"]), limit=3),
                        timeout=8.0,
                    )
                    target_norm = normalize_alias(str(person["display_name"]))
                    alias_norms = {
                        normalize_alias(str(a.get("alias") or ""))
                        for a in (person.get("aliases") or [])
                        if isinstance(a, dict) and a.get("alias")
                    }
                    for hit in babe_hits:
                        hit_norm = normalize_alias(hit.display_name)
                        if hit_norm == target_norm or (hit_norm and hit_norm in alias_norms):
                            cand_url = self._validate_babepedia_url(
                                hit.url or f"https://www.babepedia.com/babe/{hit.external_id}"
                            )
                            if cand_url:
                                babepedia_pull_url = cand_url
                                try:
                                    person = self.people_repo.add_external_id(
                                        int(person["id"]),
                                        provider="babepedia_slug",
                                        external_id=hit.external_id,
                                        url=cand_url,
                                    )
                                except (DuplicateEntityError, ValueError):
                                    pass
                                break
                except Exception as exc:
                    logger.debug("Optional Babepedia lookup during follow failed for '%s': %s", person["display_name"], exc)

        # Queue background Babepedia gallery pull + optional initial downloads from linked social/source URLs
        queued_jobs: list[dict[str, Any]] = []
        if self.worker is not None and babepedia_pull_url:
            babe_jobs = await self.worker.enqueue_downloads(
                urls=[babepedia_pull_url],
                person_id=int(person["id"]),
                person_name=str(person["display_name"]),
                source_override="Babepedia",
                tool="gallery-dl",
            )
            queued_jobs.extend(babe_jobs)

        if queue_initial_downloads and self.worker is not None and profile.source_urls:
            valid_urls: list[str] = []
            for raw_url in profile.source_urls:
                try:
                    clean_u, _ = validate_download_url(raw_url)
                    if clean_u != babepedia_pull_url and clean_u not in valid_urls:
                        valid_urls.append(clean_u)
                except InvalidDownloadUrlError:
                    continue
                if len(valid_urls) >= 3:
                    break
            if valid_urls:
                extra_jobs = await self.worker.enqueue_downloads(
                    urls=valid_urls,
                    person_id=int(person["id"]),
                    person_name=str(person["display_name"]),
                    tool="auto",
                )
                queued_jobs.extend(extra_jobs)

        # Auto-discover matching Reddit subreddits (+ search fallback) and stage ready-to-run download sources
        auto_created_schedules: list[dict[str, Any]] = []
        if self.schedules_repo is not None:
            combined_source_urls: list[str] = list(profile.source_urls)
            reddit_provider = self.registry.get("reddit")
            if reddit_provider is not None and hasattr(reddit_provider, "find_subreddits_for_person"):
                person_aliases = [
                    str(a.get("alias") or "").strip()
                    for a in (person.get("aliases") or [])
                    if isinstance(a, dict) and str(a.get("alias") or "").strip()
                ]
                try:
                    reddit_match = await asyncio.wait_for(
                        reddit_provider.find_subreddits_for_person(
                            str(person["display_name"]),
                            aliases=person_aliases,
                            max_subreddits=3,
                        ),
                        timeout=12.0,
                    )
                    matched_subs = reddit_match.get("subreddits") or []
                    chosen_subs = [s for s in matched_subs if s.get("recommended")] or matched_subs
                    for sub in chosen_subs[:3]:
                        sub_url = str(sub.get("url") or "").strip()
                        if sub_url and sub_url not in combined_source_urls:
                            combined_source_urls.append(sub_url)
                    if not chosen_subs:
                        fallback = reddit_match.get("search_fallback")
                        fb_url = str(fallback.get("url") or "").strip() if isinstance(fallback, dict) else ""
                        if fb_url and fb_url not in combined_source_urls:
                            combined_source_urls.append(fb_url)
                except Exception as exc:
                    logger.warning(
                        "Automatic Reddit subreddit discovery during follow failed for '%s': %s",
                        person["display_name"],
                        exc,
                    )

            auto_created_schedules = sync_person_download_sources(
                person,
                schedules_repo=self.schedules_repo,
                download_profiles=self.download_profiles,
                extra_source_urls=combined_source_urls,
            )

        return {
            "person": person,
            "created": created,
            "merged": merged,
            "folder_path": f"/data/{folder_rel}",
            "avatar_imported": avatar_imported,
            "queued_jobs": queued_jobs,
            "auto_created_schedules": auto_created_schedules,
        }

    # ------------------------------------------------------------------
    # Subject-First Add Flow: Babepedia + Reddit Subreddit Auto-Discovery
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_babepedia_url(raw_url: str | None) -> str | None:
        if not raw_url:
            return None
        try:
            clean_url, host = validate_download_url(raw_url)
        except InvalidDownloadUrlError:
            return None
        clean_host = host.lower().removeprefix("www.")
        if clean_host != "babepedia.com":
            return None
        parsed = urlparse(clean_url)
        if parsed.scheme.lower() != "https" or not parsed.path.startswith("/babe/"):
            return None
        return clean_url

    @staticmethod
    def _sanitize_babepedia_slug(raw_slug: str | None) -> str | None:
        cleaned = (raw_slug or "").strip().strip("/")
        if not cleaned or len(cleaned) > 120:
            return None
        if not re.fullmatch(r"[A-Za-z0-9._'\-%+]+", cleaned):
            return None
        return cleaned

    async def lookup_subject_enrichment(
        self,
        *,
        name: str,
        babepedia_slug: str | None = None,
        max_subreddits: int = 3,
    ) -> dict[str, Any]:
        """
        Preview backend discovery before adding a subject:
          1. Search Babepedia (or load a selected Babepedia slug) for portrait, bio, aliases, gallery count & socials.
          2. Discover up to 3 closest active Reddit subreddits (+ Reddit search fallback).
          3. Check whether this subject already exists in the local library.
        """
        query_name = re.sub(r"\s+", " ", (name or "").strip())
        if not query_name:
            raise ValueError("Please enter a subject name to search.")

        warnings: list[str] = []
        babepedia_provider = self.registry.get("babepedia")
        reddit_provider = self.registry.get("reddit")

        async def _lookup_babepedia() -> tuple[ProviderProfile | None, list[ProviderSearchResult]]:
            if babepedia_provider is None:
                return None, []
            candidates: list[ProviderSearchResult] = []
            try:
                candidates = await babepedia_provider.search(query_name, limit=6)
            except Exception as exc:
                logger.warning("Babepedia search failed for '%s': %s", query_name, exc)
                warnings.append("Babepedia search could not be reached right now.")

            target_slug = self._sanitize_babepedia_slug(babepedia_slug)
            if not target_slug and candidates:
                target_slug = self._sanitize_babepedia_slug(candidates[0].external_id)

            profile: ProviderProfile | None = None
            if target_slug:
                try:
                    profile = await babepedia_provider.get_profile(target_slug)
                except Exception as exc:
                    logger.warning("Babepedia profile fetch failed for '%s': %s", target_slug, exc)
                    warnings.append("Could not load full Babepedia profile details.")
            return profile, candidates

        async def _lookup_reddit(target_name: str, aliases: list[str]) -> dict[str, Any]:
            if reddit_provider is None or not hasattr(reddit_provider, "find_subreddits_for_person"):
                fb = build_reddit_search_fallback(target_name)
                fb["recommended"] = True
                return {"subreddits": [], "search_fallback": fb, "warnings": []}
            return await reddit_provider.find_subreddits_for_person(
                target_name,
                aliases=aliases,
                max_subreddits=max_subreddits,
            )

        # Query Babepedia & initial Reddit subreddit search concurrently for low latency
        babe_task = asyncio.create_task(_lookup_babepedia())
        reddit_task = asyncio.create_task(_lookup_reddit(query_name, []))
        (babe_profile, babe_candidates), reddit_data = await asyncio.gather(babe_task, reddit_task)

        effective_name = babe_profile.display_name if babe_profile else query_name
        effective_aliases = list(babe_profile.aliases) if babe_profile else []

        # If Babepedia resolved a canonical name/aliases and initial Reddit search found < max_subreddits,
        # run one fast refinement pass with the Babepedia canonical name & aliases.
        if (
            babe_profile is not None
            and len(reddit_data.get("subreddits") or []) < max_subreddits
            and (
                effective_name.lower() != query_name.lower()
                or bool(effective_aliases)
            )
        ):
            refined = await _lookup_reddit(effective_name, effective_aliases)
            if len(refined.get("subreddits") or []) >= len(reddit_data.get("subreddits") or []):
                reddit_data = refined

        for w in reddit_data.get("warnings") or []:
            if w and w not in warnings:
                warnings.append(w)

        # Serialize Babepedia match & alternative candidates
        babepedia_match: dict[str, Any] | None = None
        social_sources: list[dict[str, Any]] = []
        if babe_profile is not None:
            raw_meta = babe_profile.raw_metadata or {}
            gallery_portraits = [
                str(u) for u in (raw_meta.get("gallery_portraits") or []) if isinstance(u, str) and u.strip()
            ]
            profile_url = self._validate_babepedia_url(
                f"https://www.babepedia.com/babe/{babe_profile.external_id}"
            )
            babepedia_match = {
                "slug": babe_profile.external_id,
                "display_name": babe_profile.display_name,
                "profile_url": profile_url,
                "avatar_url": babe_profile.avatar_url,
                "cover_url": babe_profile.cover_url or babe_profile.avatar_url,
                "bio": babe_profile.bio,
                "birthdate": babe_profile.birthdate,
                "country": babe_profile.country,
                "aliases": list(babe_profile.aliases),
                "gallery_portraits": gallery_portraits[:6],
                "gallery_count": max(
                    int(raw_meta.get("gallery_count") or 0),
                    len(gallery_portraits),
                    1 if babe_profile.avatar_url else 0,
                ),
                "external_ids": [ext.to_dict() for ext in babe_profile.external_ids],
                "source_urls": list(babe_profile.source_urls),
            }
            # Extract validated downloadable social links (Instagram, Twitter/X, TikTok, etc.)
            pseudo_person = {
                "id": 0,
                "display_name": babe_profile.display_name,
                "external_ids": [ext.to_dict() for ext in babe_profile.external_ids],
            }
            detected_socials = detect_sources_for_person(
                pseudo_person,
                download_profiles=self.download_profiles,
                extra_source_urls=babe_profile.source_urls,
            )
            for ds in detected_socials:
                social_sources.append(
                    {
                        "source_slug": ds.source_slug,
                        "display_name": ds.display_name,
                        "url": ds.url,
                        "handle": ds.handle,
                    }
                )

        candidate_cards = [
            {
                "slug": c.external_id,
                "display_name": c.display_name,
                "thumbnail_url": c.thumbnail_url,
                "country": c.country,
                "summary": c.summary,
                "url": c.url,
            }
            for c in babe_candidates[:6]
        ]

        # Local library duplicate check
        ext_map, name_map = self._build_local_lookup()
        local_match: dict[str, Any] | None = None
        if babe_profile is not None:
            local_match = self._match_profile_local(babe_profile, ext_map, name_map)
        if local_match is None:
            local_match = name_map.get(normalize_alias(effective_name)) or name_map.get(
                normalize_alias(query_name)
            )

        return {
            "query": query_name,
            "resolved_name": effective_name,
            "babepedia": babepedia_match,
            "babepedia_candidates": candidate_cards,
            "reddit_subreddits": reddit_data.get("subreddits") or [],
            "reddit_search_fallback": reddit_data.get("search_fallback"),
            "social_sources": social_sources,
            "existing_person": (
                {
                    "id": local_match["id"],
                    "display_name": local_match["display_name"],
                    "is_followed": local_match["is_followed"],
                }
                if local_match is not None
                else None
            ),
            "warnings": warnings,
        }

    async def provision_subject_with_discovery(
        self,
        *,
        display_name: str,
        bio: str = "",
        birthdate: str | None = None,
        country: str | None = None,
        aliases: list[str] | None = None,
        babepedia_slug: str | None = None,
        babepedia_profile_url: str | None = None,
        avatar_url: str | None = None,
        pull_babepedia: bool = True,
        babepedia_max_items: int | None = None,
        selected_subreddits: list[str] | None = None,
        include_reddit_search_fallback: bool = False,
        reddit_search_url: str | None = None,
        selected_social_urls: list[str] | None = None,
        external_ids: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """
        Confirm & create/enrich a subject from the Add Subject preview flow:
          1. Create or safely merge the Person record with bio, aliases, and external IDs.
          2. Create /data/People/<Display Name>/ folder on disk.
          3. If pull_babepedia=True: immediately import primary portrait into Gallery/Photos
             and queue a background gallery-dl download job for the Babepedia profile URL.
          4. Stage selected Reddit subreddits, optional Reddit search fallback, and social URLs
             as ready-to-run download sources (enabled=False) on the person's profile.
        """
        clean_name = re.sub(r"\s+", " ", (display_name or "").strip())
        if not clean_name:
            raise ValueError("display_name cannot be empty.")

        clean_aliases = [a.strip() for a in (aliases or []) if a and a.strip()]
        clean_slug = self._sanitize_babepedia_slug(babepedia_slug)
        safe_babe_url = self._validate_babepedia_url(babepedia_profile_url)
        if not safe_babe_url and clean_slug:
            safe_babe_url = self._validate_babepedia_url(f"https://www.babepedia.com/babe/{clean_slug}")

        merged_ext_ids: list[dict[str, Any]] = []
        seen_ext: set[tuple[str, str]] = set()
        if clean_slug:
            merged_ext_ids.append(
                {
                    "provider": "babepedia_slug",
                    "external_id": clean_slug,
                    "url": safe_babe_url,
                    "metadata": {},
                }
            )
            seen_ext.add(("babepedia_slug", clean_slug.lower()))

        for item in external_ids or []:
            prov = str(item.get("provider") or "").strip().lower()
            ext_val = str(item.get("external_id") or "").strip()
            if not prov or not ext_val:
                continue
            key = (prov, ext_val.lower())
            if key in seen_ext:
                continue
            seen_ext.add(key)
            merged_ext_ids.append(
                {
                    "provider": prov,
                    "external_id": ext_val,
                    "url": item.get("url"),
                    "metadata": item.get("metadata") if isinstance(item.get("metadata"), dict) else {},
                }
            )

        # Check for existing person by babepedia_slug or normalized name/alias
        ext_map, name_map = self._build_local_lookup()
        existing_match: dict[str, Any] | None = None
        if clean_slug:
            existing_match = ext_map.get(("babepedia_slug", clean_slug.lower()))
        if existing_match is None:
            existing_match = name_map.get(normalize_alias(clean_name))
        if existing_match is None:
            for a in clean_aliases:
                existing_match = name_map.get(normalize_alias(a))
                if existing_match is not None:
                    break

        created = False
        merged = False
        if existing_match is None:
            person = self.people_repo.create_person(
                display_name=clean_name,
                bio=(bio or "").strip(),
                birthdate=birthdate,
                country=country,
                is_followed=True,
                aliases=clean_aliases,
                external_ids=merged_ext_ids,
            )
            created = True
        else:
            person_id = int(existing_match["id"])
            current = self.people_repo.get_person(person_id)
            updates: dict[str, Any] = {"is_followed": True}
            if not current.get("bio") and bio and bio.strip():
                updates["bio"] = bio.strip()
            if not current.get("birthdate") and birthdate:
                updates["birthdate"] = birthdate
            if not current.get("country") and country:
                updates["country"] = country
            person = self.people_repo.update_person(person_id, updates)

            for alias in clean_aliases:
                try:
                    person = self.people_repo.add_alias(person_id, alias)
                except (DuplicateEntityError, ValueError):
                    pass

            for ext in merged_ext_ids:
                try:
                    person = self.people_repo.add_external_id(
                        person_id,
                        provider=str(ext["provider"]),
                        external_id=str(ext["external_id"]),
                        url=ext.get("url"),
                        metadata=ext.get("metadata") or {},
                    )
                except (DuplicateEntityError, ValueError):
                    pass
            merged = True

        # Ensure /data/People/<Name>/ folder exists
        safe_person_folder = sanitize_path_segment(person["display_name"], fallback="Unknown Person")
        person_dir = safe_resolve(self.storage.people_dir, safe_person_folder)
        person_dir.mkdir(parents=True, exist_ok=True)
        folder_rel = self.storage.relative_media_path(person_dir)

        # Immediate Babepedia pull: import cover portrait right away + queue gallery-dl Babepedia download
        avatar_imported = False
        queued_jobs: list[dict[str, Any]] = []
        if pull_babepedia:
            if avatar_url and not person.get("avatar_media_id"):
                avatar_imported = await self._import_portrait(
                    person_id=int(person["id"]),
                    person_name=str(person["display_name"]),
                    avatar_url=avatar_url,
                )
                if avatar_imported:
                    person = self.people_repo.get_person(int(person["id"]))

            if safe_babe_url and self.worker is not None:
                queued_jobs = await self.worker.enqueue_downloads(
                    urls=[safe_babe_url],
                    person_id=int(person["id"]),
                    person_name=str(person["display_name"]),
                    source_override="Babepedia",
                    tool="gallery-dl",
                    max_items=babepedia_max_items if (babepedia_max_items and babepedia_max_items > 0) else None,
                )
        elif avatar_url and not person.get("avatar_media_id"):
            # Even when full Babepedia gallery pull is unchecked, still import her cover portrait if available
            avatar_imported = await self._import_portrait(
                person_id=int(person["id"]),
                person_name=str(person["display_name"]),
                avatar_url=avatar_url,
            )
            if avatar_imported:
                person = self.people_repo.get_person(int(person["id"]))

        # Build validated list of staged download URLs (subreddits + optional Reddit search fallback + socials)
        staged_urls: list[str] = []
        for raw_sub in selected_subreddits or []:
            safe_sub = sanitize_subreddit_name(raw_sub)
            if safe_sub:
                sub_url = f"https://www.reddit.com/r/{safe_sub}/"
                if sub_url not in staged_urls:
                    staged_urls.append(sub_url)

        if include_reddit_search_fallback:
            fallback_candidate = reddit_search_url or build_reddit_search_fallback(person["display_name"])["url"]
            validated_fb = is_safe_public_url(fallback_candidate)
            if validated_fb is not None and validated_fb[1] == "reddit.com":
                if validated_fb[0] not in staged_urls:
                    staged_urls.append(validated_fb[0])

        for raw_social in selected_social_urls or []:
            validated_soc = is_safe_public_url(str(raw_social))
            if validated_soc is not None and validated_soc[0] not in staged_urls:
                staged_urls.append(validated_soc[0])

        staged_sources: list[dict[str, Any]] = []
        if self.schedules_repo is not None and staged_urls:
            # Stage ONLY the user-selected URLs explicitly (avoiding unwanted unselected social links)
            staged_person_shell = {
                "id": int(person["id"]),
                "display_name": str(person["display_name"]),
                "external_ids": [],
            }
            staged_sources = sync_person_download_sources(
                staged_person_shell,
                schedules_repo=self.schedules_repo,
                download_profiles=self.download_profiles,
                extra_source_urls=staged_urls,
            )

        return {
            "person": person,
            "created": created,
            "merged": merged,
            "folder_path": f"/data/{folder_rel}",
            "avatar_imported": avatar_imported,
            "queued_jobs": queued_jobs,
            "staged_sources": staged_sources,
        }
