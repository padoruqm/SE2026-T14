from __future__ import annotations

from fastapi import Depends, FastAPI

from app.api.admin import router as admin_router
from app.api.annotations import router as annotations_router
from app.api.auth import router as auth_router
from app.api.datasets import router as datasets_router
from app.api.deps import current_user
from app.api.exports import router as exports_router
from app.api.inspect import router as inspect_router
from app.api.jobs import router as jobs_router
from app.api.presence import router as presence_router
from app.api.projects import router as projects_router
from app.api.sites import router as sites_router
from app.api.tiles import router as tiles_router
from app.api.viewer import router as viewer_router
from app.core.audit import install_audit
from app.core.clock import Clock, utc_now
from app.core.config import Settings
from app.core.errors import register_error_handlers
from app.db import connect, run_migrations
from app.jobs.crop import CropJobRunner
from app.jobs.runner import ConvertJobRunner
from app.jobs.sites import SiteJobRunner, SiteProcessor
from app.jobs.store import JobStore
from app.processing import PdalCropProcessor, PotreeConverterProcessor, Processor
from app.processing.pdal_site import PdalSiteProcessor
from app.services.auth import ensure_admin, ensure_dev_user, seed_users
from app.services.sites import mark_interrupted
from app.storage.local import LocalDatasetStorage
from app.storage.objects import ObjectStore


def _prepare_database(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    connection = connect(app.state.db_path)
    try:
        run_migrations(connection)
        now = app.state.clock()
        if settings.auth_disabled:
            ensure_dev_user(connection, now)
        seed_users(connection, settings.users, now)
        if not settings.auth_disabled:
            ensure_admin(connection, settings.admin_password, now)
        # Jobs live in memory: a build that was running when the process
        # stopped will never finish.
        mark_interrupted(connection, now)
    finally:
        connection.close()


def create_app(
    settings: Settings | None = None,
    processor: Processor | None = None,
    crop_processor: Processor | None = None,
    clock: Clock | None = None,
    site_processor: SiteProcessor | None = None,
    objects: ObjectStore | None = None,
) -> FastAPI:
    resolved_settings = settings or Settings.from_environment()
    app = FastAPI(title="Point Cloud Explorer API", version="1.0.0")
    app.state.settings = resolved_settings
    app.state.clock = clock or utc_now
    app.state.db_path = resolved_settings.database_path
    _prepare_database(app)
    app.state.storage = LocalDatasetStorage(
        root=resolved_settings.storage_root,
        max_upload_bytes=resolved_settings.max_upload_bytes,
        objects=objects if objects is not None else resolved_settings.object_store(),
        cache_max_bytes=resolved_settings.cache_max_bytes,
    )
    app.state.storage.min_free_bytes = resolved_settings.min_free_bytes
    # Jobs live in memory: whatever a stopped process was writing is garbage now.
    app.state.storage.clean_leftovers()
    app.state.job_store = JobStore()
    converter = processor or PotreeConverterProcessor(
        executable=resolved_settings.potree_converter_path,
        timeout_seconds=resolved_settings.conversion_timeout_seconds,
    )
    app.state.jobs = ConvertJobRunner(
        storage=app.state.storage,
        processor=converter,
        store=app.state.job_store,
        workers=resolved_settings.job_workers,
    )
    # A crop result is converted for the viewer with the same converter.
    app.state.crops = CropJobRunner(
        storage=app.state.storage,
        crop_processor=crop_processor
        or PdalCropProcessor(timeout_seconds=resolved_settings.conversion_timeout_seconds),
        convert_processor=converter,
        store=app.state.job_store,
        workers=resolved_settings.job_workers,
    )
    app.state.sites = SiteJobRunner(
        storage=app.state.storage,
        db_path=app.state.db_path,
        site_processor=site_processor
        or PdalSiteProcessor(timeout_seconds=resolved_settings.conversion_timeout_seconds),
        convert_processor=converter,
        store=app.state.job_store,
        clock=app.state.clock,
        workers=resolved_settings.job_workers,
        max_points=resolved_settings.site_max_points,
        timeout_seconds=resolved_settings.conversion_timeout_seconds,
    )
    register_error_handlers(app)
    install_audit(app)
    # Every router but auth requires a session; write routes add `require_editor`.
    protected = [Depends(current_user)]
    app.include_router(auth_router)
    app.include_router(projects_router, dependencies=protected)
    app.include_router(tiles_router, dependencies=protected)
    app.include_router(sites_router, dependencies=protected)
    app.include_router(exports_router, dependencies=protected)
    app.include_router(annotations_router, dependencies=protected)
    app.include_router(inspect_router, dependencies=protected)
    app.include_router(presence_router, dependencies=protected)
    app.include_router(admin_router, dependencies=protected)
    app.include_router(datasets_router, dependencies=protected)
    app.include_router(jobs_router, dependencies=protected)
    app.include_router(viewer_router, dependencies=protected)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


def __getattr__(name: str) -> FastAPI:
    # `uvicorn app.main:app` builds the app on first access, so importing this
    # module (tests do) does not create a database file.
    if name == "app":
        global app
        app = create_app()
        return app
    raise AttributeError(name)
