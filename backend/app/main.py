from __future__ import annotations

from fastapi import FastAPI

from app.api.annotations import router as annotations_router
from app.api.datasets import router as datasets_router
from app.api.jobs import router as jobs_router
from app.api.viewer import router as viewer_router
from app.core.config import Settings
from app.core.errors import register_error_handlers
from app.jobs.crop import CropJobRunner
from app.jobs.runner import ConvertJobRunner
from app.jobs.store import JobStore
from app.processing import PdalCropProcessor, PotreeConverterProcessor, Processor
from app.storage.local import LocalDatasetStorage


def create_app(
    settings: Settings | None = None,
    processor: Processor | None = None,
    crop_processor: Processor | None = None,
) -> FastAPI:
    resolved_settings = settings or Settings.from_environment()
    app = FastAPI(title="Point Cloud Explorer API", version="0.1.0")
    app.state.storage = LocalDatasetStorage(
        root=resolved_settings.storage_root,
        max_upload_bytes=resolved_settings.max_upload_bytes,
    )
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
        or PdalCropProcessor(
            timeout_seconds=resolved_settings.conversion_timeout_seconds
        ),
        convert_processor=converter,
        store=app.state.job_store,
        workers=resolved_settings.job_workers,
    )
    register_error_handlers(app)
    app.include_router(datasets_router)
    app.include_router(jobs_router)
    app.include_router(viewer_router)
    app.include_router(annotations_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
