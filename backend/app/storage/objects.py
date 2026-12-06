"""Object storage backed by an S3-compatible service such as MinIO."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.core.errors import ObjectStoreUnavailableError

logger = logging.getLogger(__name__)

_CHUNK = 1 << 20


class ObjectStore(Protocol):
    def put_file(self, key: str, path: Path) -> None: ...

    def get_file(self, key: str, destination: Path) -> bool:
        """Download `key` to `destination`; return False when it does not exist."""
        ...

    def size(self, key: str) -> int | None:
        """Return the object size, or None when it does not exist."""
        ...

    def stream(
        self, key: str, start: int = 0, end: int | None = None
    ) -> Iterator[bytes]:
        """Yield bytes from `start` to `end` (inclusive; None means the object end)."""
        ...

    def list(self, prefix: str) -> dict[str, int]: ...

    def delete(self, keys: list[str]) -> None: ...


@dataclass(frozen=True, slots=True)
class S3Settings:
    endpoint: str
    bucket: str
    access_key: str
    secret_key: str
    region: str = "us-east-1"


class S3ObjectStore:
    def __init__(self, settings: S3Settings) -> None:
        import boto3
        from botocore.config import Config

        self._bucket = settings.bucket
        self._endpoint = settings.endpoint
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.endpoint,
            aws_access_key_id=settings.access_key,
            aws_secret_access_key=settings.secret_key,
            region_name=settings.region,
            config=Config(
                connect_timeout=2,
                read_timeout=5,
                retries={"mode": "standard", "total_max_attempts": 1},
                s3={"addressing_style": "path"},
            ),
        )
        self._ensure_bucket()

    def _ensure_bucket(self, attempts: int = 10) -> None:
        """Create the bucket if missing, with a bounded wait for MinIO startup."""
        from botocore.exceptions import BotoCoreError, ClientError, EndpointConnectionError

        for attempt in range(attempts):
            try:
                try:
                    self._client.head_bucket(Bucket=self._bucket)
                except ClientError as error:
                    if not _bucket_missing(error):
                        raise
                    logger.info("Creating object storage bucket %s", self._bucket)
                    self._client.create_bucket(Bucket=self._bucket)
                return
            except EndpointConnectionError as error:
                if attempt == attempts - 1:
                    raise ObjectStoreUnavailableError(
                        f"Cannot connect to object storage at {self._endpoint}"
                    ) from error
                logger.info("Waiting for object storage at %s", self._endpoint)
                time.sleep(1)
            except (BotoCoreError, ClientError) as error:
                raise ObjectStoreUnavailableError(
                    "Object storage rejected the bucket request"
                ) from error

    def put_file(self, key: str, path: Path) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            self._client.upload_file(str(path), self._bucket, key)
        except (BotoCoreError, ClientError) as error:
            raise ObjectStoreUnavailableError("Could not write to object storage") from error

    def get_file(self, key: str, destination: Path) -> bool:
        from botocore.exceptions import BotoCoreError, ClientError

        partial = destination.with_name(f"{destination.name}.part")
        if partial.is_symlink():
            raise OSError("Refusing to download through a symbolic link")
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._client.download_file(self._bucket, key, str(partial))
        except (BotoCoreError, ClientError) as error:
            partial.unlink(missing_ok=True)
            if isinstance(error, ClientError) and _missing(error):
                return False
            raise ObjectStoreUnavailableError("Could not read from object storage") from error
        partial.replace(destination)
        return True

    def size(self, key: str) -> int | None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            return int(
                self._client.head_object(Bucket=self._bucket, Key=key)["ContentLength"]
            )
        except (BotoCoreError, ClientError) as error:
            if isinstance(error, ClientError) and _missing(error):
                return None
            raise ObjectStoreUnavailableError("Could not read from object storage") from error

    def stream(
        self, key: str, start: int = 0, end: int | None = None
    ) -> Iterator[bytes]:
        from botocore.exceptions import BotoCoreError, ClientError

        byte_range = f"bytes={start}-{'' if end is None else end}"
        try:
            body = self._client.get_object(
                Bucket=self._bucket, Key=key, Range=byte_range
            )["Body"]
        except (BotoCoreError, ClientError) as error:
            raise ObjectStoreUnavailableError("Could not read from object storage") from error
        try:
            yield from body.iter_chunks(_CHUNK)
        except (BotoCoreError, ClientError) as error:
            raise ObjectStoreUnavailableError("Could not read from object storage") from error
        finally:
            body.close()

    def list(self, prefix: str) -> dict[str, int]:
        from botocore.exceptions import BotoCoreError, ClientError

        found: dict[str, int] = {}
        try:
            pages = self._client.get_paginator("list_objects_v2").paginate(
                Bucket=self._bucket, Prefix=prefix
            )
            for page in pages:
                for item in page.get("Contents", []):
                    found[item["Key"]] = int(item["Size"])
        except (BotoCoreError, ClientError) as error:
            raise ObjectStoreUnavailableError("Could not list object storage") from error
        return found

    def delete(self, keys: list[str]) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            for start in range(0, len(keys), 1000):
                batch = [{"Key": key} for key in keys[start : start + 1000]]
                if batch:
                    result = self._client.delete_objects(
                        Bucket=self._bucket,
                        Delete={"Objects": batch, "Quiet": True},
                    )
                    if result.get("Errors"):
                        raise ObjectStoreUnavailableError(
                            "Object storage could not delete all requested files"
                        )
        except (BotoCoreError, ClientError) as error:
            raise ObjectStoreUnavailableError("Could not delete from object storage") from error


def _missing(error: Exception) -> bool:
    code = str(getattr(error, "response", {}).get("Error", {}).get("Code", ""))
    return code in {"404", "NoSuchKey", "NotFound"}


def _bucket_missing(error: Exception) -> bool:
    code = str(getattr(error, "response", {}).get("Error", {}).get("Code", ""))
    return code in {"404", "NoSuchBucket", "NotFound"}
