"""Whisparr v3 REST integration (/api/v3/): performer matching, monitoring status, Add & Monitor, and missing search."""

from __future__ import annotations

import logging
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

logger = logging.getLogger("centerfold.integrations.whisparr")

WhisparrMonitorState = Literal["monitored", "unmonitored", "not_in_whisparr", "unconfigured"]


def _extract_ext_id(person: dict[str, Any], provider: str) -> str | None:
    target = provider.lower()
    for ext in person.get("external_ids") or []:
        if str(ext.get("provider") or "").lower() == target:
            val = str(ext.get("external_id") or "").strip()
            if val:
                return val
    return None


def _unwrap_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return [item for item in payload["data"] if isinstance(item, dict)]
    return []


class WhisparrIntegration(ExternalIntegration):
    """Connects Centerfold to a self-hosted Whisparr v3 instance via REST API (/api/v3/)."""

    integration_key = "whisparr"
    display_name = "Whisparr (Scene Monitoring)"

    def __init__(
        self,
        config_store: IntegrationsConfigStore,
        *,
        request_fn: AsyncRequestFn | None = None,
    ) -> None:
        self._config = config_store
        self._request_fn = request_fn

    def _cfg(self) -> dict[str, Any]:
        return self._config.get_internal("whisparr")

    def base_url(self) -> str:
        return str(self._cfg().get("url") or "").strip().rstrip("/")

    def api_key(self) -> str:
        return str(self._cfg().get("api_key") or "").strip()

    def is_enabled(self) -> bool:
        return bool(self._cfg().get("enabled", False))

    def is_configured(self) -> bool:
        return bool(self.base_url() and self.api_key())

    async def _api(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        url_override: str | None = None,
        api_key_override: str | None = None,
    ) -> dict[str, Any]:
        raw_base = url_override if url_override is not None else self.base_url()
        base = validate_integration_url(raw_base, service_name="Whisparr")
        if not base:
            raise ValueError("Whisparr URL is not configured.")

        key = api_key_override.strip() if api_key_override is not None else self.api_key()
        if not key:
            raise ValueError("Whisparr API key is required.")

        endpoint = f"{base}/api/v3/{path.lstrip('/')}"
        headers = {"X-Api-Key": key, "Accept": "application/json"}

        if self._request_fn is not None:
            return await self._request_fn(method, endpoint, headers, params, json_body)
        return await request_json(
            method,
            endpoint,
            headers=headers,
            params=params,
            json_body=json_body,
            timeout=15.0,
        )

    async def test_connection(
        self,
        *,
        url_override: str | None = None,
        api_key_override: str | None = None,
    ) -> IntegrationTestResult:
        started = time.monotonic()
        try:
            status_data = await self._api(
                "GET",
                "system/status",
                url_override=url_override,
                api_key_override=api_key_override,
            )
            elapsed_ms = int((time.monotonic() - started) * 1000)
            version = str(status_data.get("version") or "unknown")
            app_name = str(status_data.get("appName") or "Whisparr")

            root_folders: list[str] = []
            quality_profiles: list[dict[str, Any]] = []
            try:
                rf_raw = await self._api(
                    "GET",
                    "rootfolder",
                    url_override=url_override,
                    api_key_override=api_key_override,
                )
                root_folders = [
                    str(r.get("path")) for r in _unwrap_list(rf_raw) if r.get("path")
                ]
            except Exception:
                pass
            try:
                qp_raw = await self._api(
                    "GET",
                    "qualityprofile",
                    url_override=url_override,
                    api_key_override=api_key_override,
                )
                quality_profiles = [
                    {"id": int(p["id"]), "name": str(p.get("name") or f"Profile {p['id']}")}
                    for p in _unwrap_list(qp_raw)
                    if p.get("id") is not None
                ]
            except Exception:
                pass

            return IntegrationTestResult(
                integration_key=self.integration_key,
                ok=True,
                message=f"Connected to {app_name} v{version} ({len(root_folders)} root folders, {len(quality_profiles)} quality profiles).",
                version=version,
                latency_ms=elapsed_ms,
                details={
                    "app_name": app_name,
                    "root_folders": root_folders,
                    "quality_profiles": quality_profiles,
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

    def _cache_whisparr_ids(
        self,
        person: dict[str, Any],
        performer: dict[str, Any],
        people_repo: PeopleRepository,
    ) -> None:
        person_id = int(person["id"])
        base = self.base_url()
        whisparr_id = performer.get("id")
        foreign_id = str(performer.get("foreignId") or "").strip()

        if whisparr_id is not None and str(whisparr_id) != _extract_ext_id(person, "whisparr_id"):
            try:
                url_slug = foreign_id or str(whisparr_id)
                people_repo.add_external_id(
                    person_id,
                    provider="whisparr_id",
                    external_id=str(whisparr_id),
                    url=f"{base}/performer/{url_slug}" if base else None,
                    metadata={"foreign_id": foreign_id or None},
                )
            except (DuplicateEntityError, ValueError):
                pass

        if foreign_id and not _extract_ext_id(person, "stashdb_id"):
            try:
                people_repo.add_external_id(
                    person_id,
                    provider="stashdb_id",
                    external_id=foreign_id,
                    url=f"https://stashdb.org/performers/{foreign_id}",
                    metadata={"source": "whisparr_sync"},
                )
            except (DuplicateEntityError, ValueError):
                pass

    async def _find_in_library(
        self,
        person: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Match a Centerfold Person against existing performers in Whisparr (/api/v3/performer)."""
        whisparr_id = _extract_ext_id(person, "whisparr_id")
        stashdb_id = _extract_ext_id(person, "stashdb_id")

        # 1. Direct lookup if cached whisparr_id is numeric
        if whisparr_id and whisparr_id.isdigit():
            try:
                perf = await self._api("GET", f"performer/{whisparr_id}")
                if isinstance(perf, dict) and perf.get("id") is not None:
                    return perf, "whisparr_id"
            except Exception:
                pass

        raw_list = await self._api("GET", "performer")
        performers = _unwrap_list(raw_list)

        # 2. Match via stashdb_id (Whisparr foreignId)
        if stashdb_id:
            target_uuid = stashdb_id.strip().lower()
            for perf in performers:
                fid = str(perf.get("foreignId") or "").strip().lower()
                if fid and fid == target_uuid:
                    return perf, "stashdb_id"

        # 3. Fallback via display_name and aliases
        targets = {normalize_alias(str(person.get("display_name") or ""))}
        for alias_row in person.get("aliases") or []:
            val = str(alias_row.get("alias") if isinstance(alias_row, dict) else alias_row).strip()
            if val:
                targets.add(normalize_alias(val))
        targets.discard("")

        for perf in performers:
            names = {
                normalize_alias(str(perf.get("fullName") or "")),
                normalize_alias(str(perf.get("name") or "")),
                normalize_alias(str(perf.get("sortName") or "")),
            }
            if targets & names:
                return perf, "name_lookup"

        return None, None

    async def _lookup_remote_performer(self, person: dict[str, Any]) -> dict[str, Any] | None:
        """Query Whisparr's /api/v3/lookup/performer endpoint by stashdb_id or display_name."""
        stashdb_id = _extract_ext_id(person, "stashdb_id")
        terms = []
        if stashdb_id:
            terms.append(f"stash:{stashdb_id}")
            terms.append(stashdb_id)
        display_name = str(person.get("display_name") or "").strip()
        if display_name:
            terms.append(display_name)

        targets = {normalize_alias(display_name)}
        for alias_row in person.get("aliases") or []:
            val = str(alias_row.get("alias") if isinstance(alias_row, dict) else alias_row).strip()
            if val:
                targets.add(normalize_alias(val))
        targets.discard("")

        for term in terms:
            try:
                raw = await self._api("GET", "lookup/performer", params={"term": term})
                candidates = _unwrap_list(raw)
            except Exception as exc:
                logger.debug("Whisparr performer lookup failed for '%s': %s", term, exc)
                continue

            if not candidates:
                continue

            # Exact foreignId match first
            if stashdb_id:
                for cand in candidates:
                    if str(cand.get("foreignId") or "").strip().lower() == stashdb_id.lower():
                        return cand

            # Exact normalized name match next
            for cand in candidates:
                cname = normalize_alias(str(cand.get("fullName") or cand.get("name") or ""))
                if cname and cname in targets:
                    return cand

            # If lookup was queried with a specific StashDB UUID and returned a single match
            if stashdb_id and term in (stashdb_id, f"stash:{stashdb_id}") and len(candidates) == 1:
                return candidates[0]

        return None

    def _build_status_payload(
        self,
        *,
        status_label: WhisparrMonitorState,
        performer: dict[str, Any] | None = None,
        lookup: dict[str, Any] | None = None,
        match_method: str | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        base = self.base_url()
        whisparr_id = int(performer["id"]) if performer and performer.get("id") is not None else None
        foreign_id = (
            str(performer.get("foreignId") or "").strip() or None
            if performer
            else (str(lookup.get("foreignId") or "").strip() or None if lookup else None)
        )
        full_name = (
            str(performer.get("fullName") or performer.get("name") or "").strip() or None
            if performer
            else (str(lookup.get("fullName") or lookup.get("name") or "").strip() or None if lookup else None)
        )
        url_slug = foreign_id or (str(whisparr_id) if whisparr_id is not None else None)

        return {
            "enabled": self.is_enabled(),
            "configured": self.is_configured(),
            "status": status_label,
            "match_method": match_method,
            "whisparr_id": whisparr_id,
            "foreign_id": foreign_id,
            "full_name": full_name,
            "monitored": bool(performer.get("monitored", False)) if performer else False,
            "quality_profile_id": performer.get("qualityProfileId") if performer else None,
            "root_folder_path": performer.get("rootFolderPath") if performer else None,
            "whisparr_url": f"{base}/performer/{url_slug}" if (base and performer and url_slug) else None,
            "can_add": bool(performer is None and (lookup is not None or bool(foreign_id))),
            "error": error,
        }

    async def get_performer_status(
        self,
        person: dict[str, Any],
        people_repo: PeopleRepository,
    ) -> dict[str, Any]:
        if not self.is_enabled() or not self.is_configured():
            return self._build_status_payload(status_label="unconfigured")

        try:
            performer, match_method = await self._find_in_library(person)
            if performer is not None:
                self._cache_whisparr_ids(person, performer, people_repo)
                state: WhisparrMonitorState = (
                    "monitored" if bool(performer.get("monitored", False)) else "unmonitored"
                )
                return self._build_status_payload(
                    status_label=state,
                    performer=performer,
                    match_method=match_method,
                )

            lookup = await self._lookup_remote_performer(person)
            return self._build_status_payload(
                status_label="not_in_whisparr",
                lookup=lookup,
            )
        except Exception as exc:
            return self._build_status_payload(status_label="not_in_whisparr", error=str(exc))

    async def _resolve_add_defaults(
        self,
        *,
        root_folder_path: str | None = None,
        quality_profile_id: int | None = None,
    ) -> tuple[str, int]:
        cfg = self._cfg()
        rf = (root_folder_path or str(cfg.get("root_folder_path") or "")).strip()
        if not rf:
            rf_list = _unwrap_list(await self._api("GET", "rootfolder"))
            if rf_list and rf_list[0].get("path"):
                rf = str(rf_list[0]["path"])
        if not rf:
            raise ValueError("No Whisparr root folder is configured. Add a root folder in Whisparr first.")

        qp = quality_profile_id or cfg.get("quality_profile_id")
        if qp is None:
            qp_list = _unwrap_list(await self._api("GET", "qualityprofile"))
            if qp_list and qp_list[0].get("id") is not None:
                qp = int(qp_list[0]["id"])
        if qp is None:
            raise ValueError("No Whisparr quality profile found.")
        return rf, int(qp)

    async def add_and_monitor_performer(
        self,
        person: dict[str, Any],
        people_repo: PeopleRepository,
        *,
        root_folder_path: str | None = None,
        quality_profile_id: int | None = None,
        search_on_add: bool = True,
    ) -> dict[str, Any]:
        """Add the subject to Whisparr (or enable monitoring if already present) and persist whisparr_id."""
        if not self.is_enabled() or not self.is_configured():
            raise ValueError("Whisparr integration is not enabled or configured.")

        existing, match_method = await self._find_in_library(person)
        if existing is not None:
            updated_payload = dict(existing)
            updated_payload["monitored"] = True
            updated = await self._api("PUT", f"performer/{existing['id']}", json_body=updated_payload)
            final_perf = updated if isinstance(updated, dict) and updated.get("id") else updated_payload
            self._cache_whisparr_ids(person, final_perf, people_repo)
            status = self._build_status_payload(
                status_label="monitored",
                performer=final_perf,
                match_method=match_method,
            )
            return {
                "ok": True,
                "action": "monitor",
                "message": f"Enabled monitoring for {final_perf.get('fullName') or person['display_name']} in Whisparr.",
                "command_id": None,
                "status": status,
            }

        lookup = await self._lookup_remote_performer(person)
        foreign_id = (
            str(lookup.get("foreignId") or "").strip()
            if lookup
            else (_extract_ext_id(person, "stashdb_id") or "")
        )
        if not foreign_id:
            raise ValueError(
                f"Could not resolve '{person['display_name']}' in Whisparr lookup. "
                "Link a StashDB ID or verify the performer exists on StashDB."
            )

        rf_path, qp_id = await self._resolve_add_defaults(
            root_folder_path=root_folder_path,
            quality_profile_id=quality_profile_id,
        )
        full_name = (
            str(lookup.get("fullName") or lookup.get("name") or "").strip()
            if lookup
            else str(person.get("display_name") or "").strip()
        )
        create_body = {
            "foreignId": foreign_id,
            "fullName": full_name,
            "monitored": True,
            "qualityProfileId": qp_id,
            "rootFolderPath": rf_path,
            "searchOnAdd": bool(search_on_add),
        }
        created = await self._api("POST", "performer", json_body=create_body)
        if not isinstance(created, dict) or created.get("id") is None:
            raise RuntimeError("Whisparr did not return a created performer object.")

        self._cache_whisparr_ids(person, created, people_repo)
        status = self._build_status_payload(
            status_label="monitored",
            performer=created,
            match_method="whisparr_id",
        )
        return {
            "ok": True,
            "action": "add_and_monitor",
            "message": f"Added and monitored {full_name} in Whisparr ({rf_path}).",
            "command_id": None,
            "status": status,
        }

    async def trigger_missing_search(
        self,
        person: dict[str, Any],
        people_repo: PeopleRepository,
    ) -> dict[str, Any]:
        """Trigger a Whisparr v3 performer missing-scene search command."""
        if not self.is_enabled() or not self.is_configured():
            raise ValueError("Whisparr integration is not enabled or configured.")

        existing, match_method = await self._find_in_library(person)
        if existing is None or existing.get("id") is None:
            raise ValueError(
                f"'{person['display_name']}' is not in Whisparr yet. Use 'Add & Monitor in Whisparr' first."
            )

        self._cache_whisparr_ids(person, existing, people_repo)
        performer_id = int(existing["id"])
        cmd = await self._api(
            "POST",
            "command",
            json_body={
                "name": "PerformerSearch",
                "performerId": performer_id,
                "performerIds": [performer_id],
            },
        )
        cmd_id = cmd.get("id")
        state: WhisparrMonitorState = (
            "monitored" if bool(existing.get("monitored", False)) else "unmonitored"
        )
        status = self._build_status_payload(
            status_label=state,
            performer=existing,
            match_method=match_method,
        )
        return {
            "ok": True,
            "action": "missing_search",
            "message": f"Triggered Whisparr missing scene search for {existing.get('fullName') or person['display_name']}"
            + (f" (command #{cmd_id})." if cmd_id is not None else "."),
            "command_id": int(cmd_id) if isinstance(cmd_id, int) else None,
            "status": status,
        }
