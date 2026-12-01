from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from app.core.errors import NotFoundError
from app.storage.local import LocalDatasetStorage


class AnnotationService:
    """Annotations of a dataset, stored as one JSON list per dataset.

    Positions are kept exactly as the client sent them, in the dataset CRS; any
    conversion (for example to WGS84) belongs to export, not to storage.
    """

    def __init__(self, storage: LocalDatasetStorage) -> None:
        self._storage = storage

    def list(self, dataset_id: str) -> list[dict[str, Any]]:
        self._require_dataset(dataset_id)
        return self._storage.read_annotations(dataset_id)

    def create(self, dataset_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Add an annotation built from `fields` (x, y, z, title, description,
        attributes) and return it with its new id and creation time."""
        self._require_dataset(dataset_id)
        annotation = {
            "id": f"an_{uuid4().hex}",
            **fields,
            "createdAt": datetime.now(UTC).isoformat(timespec="microseconds"),
        }
        # Read and write without an await in between, so requests on the event
        # loop cannot interleave and lose an annotation.
        annotations = self._storage.read_annotations(dataset_id)
        annotations.append(annotation)
        self._storage.write_annotations(dataset_id, annotations)
        return annotation

    def delete(self, dataset_id: str, annotation_id: str) -> None:
        self._require_dataset(dataset_id)
        annotations = self._storage.read_annotations(dataset_id)
        kept = [item for item in annotations if item.get("id") != annotation_id]
        if len(kept) == len(annotations):
            raise NotFoundError("Annotation not found")
        self._storage.write_annotations(dataset_id, kept)

    def _require_dataset(self, dataset_id: str) -> None:
        if self._storage.read_record(dataset_id) is None:
            raise NotFoundError("Point cloud not found")
