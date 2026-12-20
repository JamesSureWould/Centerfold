"""Discovery & Follow orchestration: library cross-referencing, person merge/create, portrait import, and initial downloads."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any, Callable, Coroutine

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
from app.services.download_profiles import DownloadProfilesStore
from app.services.downloader import InvalidDownloadUrlError, validate_download_url
from app.services.media_processor import MediaProcessor
from app.services.person_sources import sync_person_download_sources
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
        """Safely download portrait image into /media/People/<Name>/_General/Photos/, cache thumbnail, and set avatar."""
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
            source_id = self.media_repo.get_or_create_source("_General", category="general")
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
          4. Import portrait into _General/Photos and set avatar_media_id if missing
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

        # Optionally queue initial downloads from linked social/source URLs (capped at 3)
        queued_jobs: list[dict[str, Any]] = []
        if queue_initial_downloads and self.worker is not None and profile.source_urls:
            valid_urls: list[str] = []
            for raw_url in profile.source_urls:
                try:
                    clean_u, _ = validate_download_url(raw_url)
                    if clean_u not in valid_urls:
                        valid_urls.append(clean_u)
                except InvalidDownloadUrlError:
                    continue
                if len(valid_urls) >= 3:
                    break
            if valid_urls:
                queued_jobs = await self.worker.enqueue_downloads(
                    urls=valid_urls,
                    person_id=int(person["id"]),
                    person_name=str(person["display_name"]),
                    tool="auto",
                )

        # Auto-populate ready-to-run download source tasks from detected handles and linked URLs
        auto_created_schedules: list[dict[str, Any]] = []
        if self.schedules_repo is not None:
            auto_created_schedules = sync_person_download_sources(
                person,
                schedules_repo=self.schedules_repo,
                download_profiles=self.download_profiles,
                extra_source_urls=profile.source_urls,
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
