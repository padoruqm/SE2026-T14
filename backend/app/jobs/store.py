from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import uuid4


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


_ALLOWED_TRANSITIONS = {
    JobState.QUEUED: frozenset({JobState.RUNNING, JobState.CANCELLED}),
    JobState.RUNNING: frozenset({JobState.SUCCEEDED, JobState.FAILED, JobState.CANCELLED}),
    JobState.SUCCEEDED: frozenset(),
    JobState.FAILED: frozenset(),
    JobState.CANCELLED: frozenset(),
}
ACTIVE_STATES = frozenset({JobState.QUEUED, JobState.RUNNING})


@dataclass(frozen=True, slots=True)
class JobError:
    code: str
    message: str


@dataclass(slots=True)
class Job:
    id: str
    type: str
    point_cloud_id: str
    state: JobState = JobState.QUEUED
    progress: int | None = None
    result_id: str | None = None
    error: JobError | None = None

    def report_progress(self, progress: int) -> None:
        if self.state is not JobState.RUNNING:
            raise ValueError("Only a running job can report progress")
        if not 0 <= progress <= 99:
            raise ValueError("Active job progress must be between 0 and 99")
        if self.progress is None or progress > self.progress:
            self.progress = progress

    def transition_to(
        self,
        state: JobState,
        *,
        progress: int | None = None,
        result_id: str | None = None,
        error: JobError | None = None,
    ) -> None:
        if state not in _ALLOWED_TRANSITIONS[self.state]:
            raise ValueError(f"Cannot transition a {self.state} job to {state}")
        if progress is not None and not 0 <= progress <= 100:
            raise ValueError("Job progress must be between 0 and 100")
        if state is JobState.SUCCEEDED and (
            progress != 100 or result_id is None or error is not None
        ):
            raise ValueError("A successful job requires a complete result")
        if state is JobState.FAILED and (error is None or result_id is not None):
            raise ValueError("A failed job requires an error and no result")
        if state in {JobState.QUEUED, JobState.RUNNING} and (
            result_id is not None or error is not None
        ):
            raise ValueError("An active job cannot have a result or error")

        self.state = state
        self.progress = progress
        self.result_id = result_id
        self.error = error


class JobStore:
    """In-memory job registry; jobs are lost when the process restarts.

    Finished jobs are kept for clients still polling them, up to `keep_finished`; older
    finished ones are dropped so the registry does not grow for the life of the process.
    Queued and running jobs are always kept.
    """

    def __init__(self, keep_finished: int = 500) -> None:
        self._jobs: dict[str, Job] = {}
        self._keep_finished = keep_finished

    def create(self, job_type: str, point_cloud_id: str) -> Job:
        job = Job(id=f"job_{uuid4().hex}", type=job_type, point_cloud_id=point_cloud_id)
        self._jobs[job.id] = job
        self._evict()
        return job

    def _evict(self) -> None:
        finished = [job_id for job_id, job in self._jobs.items() if job.state not in ACTIVE_STATES]
        # Oldest first: the registry keeps insertion order.
        for job_id in finished[: max(0, len(finished) - self._keep_finished)]:
            del self._jobs[job_id]

    def active(self) -> list[Job]:
        """Queued and running jobs, oldest first."""
        return [job for job in self._jobs.values() if job.state in ACTIVE_STATES]

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def latest(self, job_type: str, point_cloud_id: str) -> Job | None:
        """Return the most recently created job of this type for the point cloud."""
        for job in reversed(self._jobs.values()):
            if job.type == job_type and job.point_cloud_id == point_cloud_id:
                return job
        return None

    def has_any_active(self, point_cloud_id: str) -> bool:
        """Whether a queued or running job of any type works on the point cloud."""
        return any(
            job.point_cloud_id == point_cloud_id and job.state in ACTIVE_STATES
            for job in self._jobs.values()
        )

    def has_active(self, job_type: str, point_cloud_id: str) -> bool:
        return any(
            job.type == job_type
            and job.point_cloud_id == point_cloud_id
            and job.state in ACTIVE_STATES
            for job in self._jobs.values()
        )
