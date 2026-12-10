from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from app.core.clock import Clock
from app.core.errors import ConflictError, NotFoundError
from app.db import connect
from app.jobs.store import Job, JobError, JobState, JobStore
from app.processing import ProcessingContext, Processor
from app.processing.errors import (
    ProcessingInputError,
    ProcessorExecutionError,
    ProcessorTimeoutError,
    ProcessorUnavailableError,
)
from app.services import sites as sites_service
from app.services.datasets import DatasetService
from app.services.las_metadata import LasMetadata
from app.services.sites import Site
from app.services.tiles import Tile
from app.storage.local import LocalDatasetStorage

logger = logging.getLogger(__name__)

_PROCESSOR_FAILURES = (
    ProcessorExecutionError,
    ProcessorTimeoutError,
    ProcessorUnavailableError,
)
# Share of a build's progress spent in PDAL; the rest is the viewer conversion.
_PDAL_SHARE = 40


class SiteProcessor(Protocol):
    def build(
        self,
        inputs: Sequence[Path],
        polygon: Sequence[Sequence[float]],
        ops: Sequence[Mapping[str, Any]],
        output: Path,
    ) -> LasMetadata: ...


class _JobFailed(Exception):
    def __init__(self, code: str, message: str, *, log_level: int = logging.ERROR) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.log_level = log_level


def _points(count: int) -> str:
    return f"{count / 1e6:.1f} M" if count >= 1_000_000 else f"{count:,}"


class SiteJobRunner:
    """Build sites in the background with a bounded worker pool.

    A build crops every tile of the site's layer to the site polygon, applies
    the recipe, writes one LAZ with PDAL, converts it for the viewer and
    registers it as a new dataset; the previous dataset is deleted only after
    that.
    """

    def __init__(
        self,
        storage: LocalDatasetStorage,
        db_path: Path,
        site_processor: SiteProcessor,
        convert_processor: Processor,
        store: JobStore,
        clock: Clock,
        workers: int = 1,
        max_points: int | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        if workers < 1:
            raise ValueError("workers must be at least one")
        self._storage = storage
        self._db_path = db_path
        self._pdal = site_processor
        self._convert = convert_processor
        self._store = store
        self._clock = clock
        self._datasets = DatasetService(storage, store)
        self._slots = asyncio.Semaphore(workers)
        self._tasks: set[asyncio.Task[None]] = set()
        self._max_points = max_points
        self._timeout_seconds = timeout_seconds

    def is_busy(self, site_id: str) -> bool:
        return self._store.has_any_active(site_id)

    def _require_idle(self, site_id: str) -> None:
        if self.is_busy(site_id):
            raise ConflictError("A build of this site is already running")

    def _spawn(self, coroutine) -> None:  # type: ignore[no-untyped-def]
        task = asyncio.create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def start_build(self, connection, site: Site) -> Job:  # type: ignore[no-untyped-def]
        self._require_idle(site.id)
        layer_id, tiles = sites_service.build_tiles(connection, site)
        chosen = sites_service.intersecting_tiles(site.polygon_crs, tiles)
        if not chosen:
            raise ConflictError("The site does not overlap any tile of its survey layer")
        if self._max_points is not None:
            estimate = sites_service.estimate_size(connection, site)
            if estimate.points > self._max_points:
                raise ConflictError(
                    f"The site is too large: about {_points(estimate.points)} points, "
                    f"the limit is {_points(self._max_points)}. Draw a smaller site or "
                    "split it in several."
                )
        self._storage.ensure_free()
        sites_service.mark_building(connection, site.id, self._clock())
        job = self._store.create("site-build", site.id)
        logger.info("Site build queued", extra=self._log_context(job))
        self._spawn(self._run_build(job, site, layer_id, chosen))
        return job

    async def _run(
        self,
        job: Job,
        work: Callable[[Path], Any],
        on_failure: Callable[[str], None] | None = None,
    ) -> None:
        async with self._slots:
            staging: Path | None = None
            try:
                job.transition_to(JobState.RUNNING)
                staging = self._storage.new_staging_dir(job.point_cloud_id)
                result_id = await work(staging)
            except _JobFailed as failure:
                self._fail(job, failure.code, failure.message, failure.log_level, on_failure)
            except Exception:
                logger.exception("Job failed unexpectedly", extra=self._log_context(job))
                self._fail(
                    job, "INTERNAL_ERROR", "The job failed unexpectedly", on_failure=on_failure
                )
            else:
                job.transition_to(JobState.SUCCEEDED, progress=100, result_id=result_id)
                logger.info("Job succeeded", extra=self._log_context(job))
            finally:
                if staging is not None:
                    self._storage.discard_staging_dir(staging)

    async def _run_build(self, job: Job, site: Site, layer_id: str, tiles: list[Tile]) -> None:
        def mark_failed(message: str) -> None:
            connection = connect(self._db_path)
            try:
                sites_service.fail_build(connection, site.id, message, self._clock())
            finally:
                connection.close()

        await self._run(
            job,
            lambda staging: self._build(job, staging, site, layer_id, tiles),
            mark_failed,
        )

    async def _build(
        self, job: Job, staging: Path, site: Site, layer_id: str, tiles: list[Tile]
    ) -> str:
        inputs: list[Path] = []
        for tile in tiles:
            path = await asyncio.to_thread(self._storage.tile_path, site.project_id, tile.id)
            if path is None:
                raise _JobFailed("NOT_FOUND", "A tile file of this site is missing")
            inputs.append(path)
        output = staging / "site.laz"
        self._report_progress(job, 1)
        metadata: LasMetadata = await self._execute(
            job,
            "PDAL",
            self._pdal.build,
            inputs,
            site.polygon_crs,
            site.recipe["ops"],
            output,
        )
        if metadata.point_count == 0:
            raise _JobFailed(
                "EMPTY_RESULT",
                "The site and its recipe keep no points",
                log_level=logging.INFO,
            )
        self._report_progress(job, _PDAL_SHARE)
        loop = asyncio.get_running_loop()

        def report_conversion(progress: int) -> None:
            share = _PDAL_SHARE + progress * (99 - _PDAL_SHARE) // 100
            loop.call_soon_threadsafe(self._report_progress, job, share)

        viewer = await self._execute(
            job,
            "conversion",
            self._convert.execute,
            ProcessingContext(
                input_path=output,
                output_directory=staging / "viewer",
                progress_callback=report_conversion,
            ),
            {},
        )
        dataset = await asyncio.to_thread(
            self._datasets.create_standalone,
            f"{site.name}.laz",
            metadata,
            viewer.output_directory,
            output,
        )
        connection = connect(self._db_path)
        try:
            before = sites_service.finish_build(
                connection,
                site.id,
                site,
                layer_id,
                dataset.id,
                metadata.point_count,
                metadata.bounds,
                [tile.id for tile in tiles],
                self._clock(),
            )
        except BaseException:
            self._datasets.delete(dataset.id)
            raise
        finally:
            connection.close()
        if before is None:
            await asyncio.to_thread(self._datasets.delete, dataset.id)
            raise _JobFailed(
                "NOT_FOUND", "The site was deleted during the build", log_level=logging.WARNING
            )
        if before.dataset_id is not None and before.dataset_id != dataset.id:
            await asyncio.to_thread(self._discard_dataset, job, before.dataset_id)
        return dataset.id

    def _discard_dataset(self, job: Job, dataset_id: str) -> None:
        try:
            self._datasets.delete(dataset_id)
        except NotFoundError:
            pass
        except Exception:
            logger.exception(
                "Could not delete the previous dataset %s",
                dataset_id,
                extra=self._log_context(job),
            )

    async def _execute(self, job: Job, step: str, function, *args):  # type: ignore[no-untyped-def]
        try:
            return await asyncio.get_running_loop().run_in_executor(None, function, *args)
        except ProcessingInputError as exc:
            logger.warning("%s rejected its input: %s", step, exc, extra=self._log_context(job))
            raise _JobFailed(
                "INVALID_POINT_CLOUD", f"The point cloud could not be processed: {exc}"
            ) from exc
        except ProcessorTimeoutError as exc:
            what = "3D conversion" if step == "conversion" else "PDAL step"
            limit = f" after {self._timeout_seconds / 60:.0f} min" if self._timeout_seconds else ""
            logger.error("%s timed out: %s", step, exc, extra=self._log_context(job))
            raise _JobFailed(
                "TIMEOUT",
                f"The {what} took too long and was stopped{limit}. Try a smaller site, or "
                "ask the admin to raise the time limit.",
            ) from exc
        except _PROCESSOR_FAILURES as exc:
            logger.error(
                "%s failed: %s (exit code %s)\n%s",
                step,
                exc,
                getattr(exc, "return_code", None),
                getattr(exc, "stderr", None) or "",
                extra=self._log_context(job),
            )
            what = "viewer conversion" if step == "conversion" else "PDAL step"
            raise _JobFailed("INTERNAL_ERROR", f"The {what} failed") from exc

    def _fail(
        self,
        job: Job,
        code: str,
        message: str,
        log_level: int = logging.ERROR,
        on_failure: Callable[[str], None] | None = None,
    ) -> None:
        job.transition_to(JobState.FAILED, error=JobError(code=code, message=message))
        logger.log(log_level, "Job failed with code %s", code, extra=self._log_context(job))
        if on_failure is not None:
            try:
                on_failure(message)
            except Exception:
                logger.exception("Could not record the failure", extra=self._log_context(job))

    @staticmethod
    def _report_progress(job: Job, progress: int) -> None:
        if job.state is JobState.RUNNING:
            job.report_progress(progress)

    @staticmethod
    def _log_context(job: Job) -> dict[str, str]:
        return {
            "component": "jobs",
            "job_id": job.id,
            "job_type": job.type,
            "site_id": job.point_cloud_id,
        }
