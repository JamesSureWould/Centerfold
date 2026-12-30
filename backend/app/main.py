"""FastAPI entrypoint serving Centerfold API v1, download/scan worker, metadata providers, and compiled React assets."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from app.api.routes import router as api_v1_router
from app.classifier import ClassificationPipeline, Stage1RulesClassifier
from app.config import Settings, get_settings
from app.db.database import Database
from app.db.repositories import (
    JobRepository,
    MediaRepository,
    PeopleRepository,
    ScheduleRepository,
    TagRepository,
)
from app.integrations import (
    IntegrationRegistry,
    IntegrationsConfigStore,
    StashIntegration,
    WhisparrIntegration,
)
from app.providers import (
    BabepediaProvider,
    DiscoverBoardsStore,
    ProviderConfigStore,
    ProviderRegistry,
    RedditVisualProvider,
    StashDBProvider,
    TMDBProvider,
)
from app.services.discovery import DiscoveryService
from app.services.download_profiles import DownloadProfilesStore
from app.services.downloader import DownloadRunner
from app.services.media_processor import MediaProcessor
from app.services.preferences import PreferencesStore
from app.services.scanner import LibraryScanner
from app.services.scheduler import DownloadScheduler
from app.services.staging import StagingPipeline
from app.services.tags_sync import TagsSyncService
from app.services.worker import BackgroundWorker
from app.storage import PathConfinementError, StorageManager, safe_resolve

logger = logging.getLogger("centerfold")


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        storage = StorageManager(
            config_dir=cfg.config_dir,
            media_dir=cfg.media_dir,
            default_sources_yaml=cfg.default_sources_yaml,
        )
        storage.bootstrap()

        db = Database(cfg.db_path)
        applied = db.run_migrations()
        if applied:
            logger.info("Applied SQLite migrations: %s", ", ".join(applied))

        stage1 = Stage1RulesClassifier(storage.sources_yaml_path)
        pipeline = ClassificationPipeline(stage1=stage1)

        # Phase 4+: Provider config store, Discover Boards store & MetadataProvider registry
        provider_config = ProviderConfigStore(cfg.providers_config_path)
        discover_boards = DiscoverBoardsStore(cfg.discover_boards_path)
        stashdb_provider = StashDBProvider(provider_config)
        providers = ProviderRegistry()
        providers.register(TMDBProvider(provider_config))
        providers.register(BabepediaProvider(provider_config, cache_dir=storage.providers_cache_dir))
        providers.register(stashdb_provider)
        providers.register(
            RedditVisualProvider(provider_config, registry=providers, cookies_path=cfg.cookies_path)
        )

        # External Integrations (Stash GraphQL & Whisparr v3 REST)
        integrations_config = IntegrationsConfigStore(cfg.integrations_config_path)
        integrations = IntegrationRegistry()
        stash_integration = StashIntegration(integrations_config)
        whisparr_integration = WhisparrIntegration(integrations_config)
        integrations.register(stash_integration)
        integrations.register(whisparr_integration)

        people_repo = PeopleRepository(db)
        media_repo = MediaRepository(db)
        jobs_repo = JobRepository(db)
        schedules_repo = ScheduleRepository(db)
        tags_repo = TagRepository(db)
        download_profiles = DownloadProfilesStore(cfg.download_profiles_path)
        preferences_store = PreferencesStore(cfg.preferences_path)

        processor = MediaProcessor(
            storage,
            thumbnail_max_dim=cfg.thumbnail_max_dim,
            preview_duration_sec=cfg.preview_duration_sec,
        )
        scanner = LibraryScanner(
            storage=storage,
            people_repo=people_repo,
            media_repo=media_repo,
            jobs_repo=jobs_repo,
            processor=processor,
        )
        downloader = DownloadRunner(
            storage=storage,
            cookies_path=cfg.cookies_path,
            archives_dir=cfg.archives_dir,
            timeout_sec=cfg.download_timeout_sec,
        )
        staging = StagingPipeline(
            storage=storage,
            people_repo=people_repo,
            media_repo=media_repo,
            jobs_repo=jobs_repo,
            processor=processor,
            classifier=pipeline,
        )
        worker = BackgroundWorker(
            jobs_repo=jobs_repo,
            scanner=scanner,
            downloader=downloader,
            staging=staging,
            download_profiles=download_profiles,
            rate_limit_sec=cfg.download_rate_limit_sec,
            default_max_attempts=cfg.download_max_attempts,
            retry_backoff_sec=cfg.download_retry_backoff_sec,
        )
        scheduler = DownloadScheduler(
            schedules_repo=schedules_repo,
            people_repo=people_repo,
            worker=worker,
            download_profiles=download_profiles,
        )
        tags_sync = TagsSyncService(
            db=db,
            tags_repo=tags_repo,
            stash=stash_integration,
            stashdb=stashdb_provider,
        )
        discovery = DiscoveryService(
            registry=providers,
            storage=storage,
            people_repo=people_repo,
            media_repo=media_repo,
            processor=processor,
            worker=worker,
            schedules_repo=schedules_repo,
            download_profiles=download_profiles,
        )
        await worker.start()
        await scheduler.start()

        application.state.settings = cfg
        application.state.storage = storage
        application.state.db = db
        application.state.people_repo = people_repo
        application.state.media_repo = media_repo
        application.state.jobs_repo = jobs_repo
        application.state.schedules_repo = schedules_repo
        application.state.tags_repo = tags_repo
        application.state.download_profiles = download_profiles
        application.state.preferences_store = preferences_store
        application.state.processor = processor
        application.state.scanner = scanner
        application.state.downloader = downloader
        application.state.staging = staging
        application.state.worker = worker
        application.state.scheduler = scheduler
        application.state.tags_sync = tags_sync
        application.state.classifier = pipeline
        application.state.provider_config = provider_config
        application.state.discover_boards = discover_boards
        application.state.providers = providers
        application.state.discovery = discovery
        application.state.integrations_config = integrations_config
        application.state.integrations = integrations
        application.state.stash = stash_integration
        application.state.whisparr = whisparr_integration

        logger.info(
            "Centerfold %s ready (config=%s, media=%s, rules=%d, providers=%d)",
            cfg.app_version,
            storage.config_dir,
            storage.media_dir,
            len(stage1.rules),
            len(providers.list_providers()),
        )
        try:
            yield
        finally:
            await scheduler.stop()
            await worker.stop()

    application = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        lifespan=lifespan,
    )
    application.include_router(api_v1_router)

    static_dir = cfg.static_dir.resolve()
    index_html = static_dir / "index.html"

    @application.get(
        "/{full_path:path}",
        include_in_schema=False,
        response_class=FileResponse,
        response_model=None,
    )
    async def serve_spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        if not static_dir.exists() or not index_html.exists():
            raise HTTPException(
                status_code=404,
                detail="Frontend build not present. Run 'npm run build' or start via Docker.",
            )

        if full_path:
            try:
                candidate = safe_resolve(static_dir, full_path)
            except PathConfinementError as exc:
                raise HTTPException(status_code=400, detail="Invalid asset path.") from exc
            if candidate.is_file():
                return FileResponse(candidate)

        return FileResponse(index_html)

    return application


app = create_app()
