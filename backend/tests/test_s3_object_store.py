"""S3 client tests against a real server such as MinIO.

Set APP_TEST_S3_ENDPOINT and optionally APP_TEST_S3_ACCESS_KEY,
APP_TEST_S3_SECRET_KEY, and APP_TEST_S3_BUCKET.
"""

from __future__ import annotations

import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from botocore.exceptions import ClientError, EndpointConnectionError

from app.core.errors import ObjectStoreUnavailableError
from app.storage.objects import S3ObjectStore, S3Settings

ENDPOINT = os.getenv("APP_TEST_S3_ENDPOINT")


class S3ObjectStoreStartupTest(unittest.TestCase):
    def test_creates_bucket_when_it_does_not_exist(self) -> None:
        client = mock.Mock()
        client.head_bucket.side_effect = ClientError(
            {"Error": {"Code": "NoSuchBucket"}}, "HeadBucket"
        )
        with mock.patch("boto3.client", return_value=client):
            S3ObjectStore(
                S3Settings(
                    endpoint="http://minio",
                    bucket="pce",
                    access_key="pce",
                    secret_key="pce-minio-dev",
                )
            )

        client.create_bucket.assert_called_once_with(Bucket="pce")

    def test_connection_failure_has_a_bounded_retry_and_returns_503(self) -> None:
        client = mock.Mock()
        client.head_bucket.side_effect = EndpointConnectionError(
            endpoint_url="http://minio"
        )
        with (
            mock.patch("boto3.client", return_value=client),
            mock.patch("app.storage.objects.time.sleep"),
        ):
            with self.assertRaises(ObjectStoreUnavailableError) as raised:
                S3ObjectStore(
                    S3Settings(
                        endpoint="http://minio",
                        bucket="pce",
                        access_key="pce",
                        secret_key="pce-minio-dev",
                    )
                )

        self.assertEqual(503, raised.exception.status_code)
        self.assertEqual(10, client.head_bucket.call_count)


@unittest.skipUnless(ENDPOINT, "APP_TEST_S3_ENDPOINT is not set")
class S3ObjectStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = S3ObjectStore(
            S3Settings(
                endpoint=ENDPOINT or "",
                bucket=os.getenv(
                    "APP_TEST_S3_BUCKET", f"pce-test-{uuid.uuid4().hex[:12]}"
                ),
                access_key=os.getenv("APP_TEST_S3_ACCESS_KEY", "pce"),
                secret_key=os.getenv("APP_TEST_S3_SECRET_KEY", "pce-minio-dev"),
            )
        )

    def test_files_round_trip_with_ranges_listing_and_deletion(self) -> None:
        source = self.root / "octree.bin"
        source.write_bytes(bytes(range(256)) * 40_000)
        self.store.put_file("converted/pc_1/octree.bin", source)
        metadata = self.root / "metadata.json"
        metadata.write_text("{}", encoding="utf-8")
        self.store.put_file("converted/pc_1/metadata.json", metadata)

        self.assertEqual(source.stat().st_size, self.store.size("converted/pc_1/octree.bin"))
        self.assertIsNone(self.store.size("converted/pc_1/missing"))
        self.assertEqual(
            bytes(range(10, 20)),
            b"".join(self.store.stream("converted/pc_1/octree.bin", 10, 19)),
        )
        self.assertEqual(
            {
                "converted/pc_1/metadata.json": 2,
                "converted/pc_1/octree.bin": 10_240_000,
            },
            self.store.list("converted/pc_1/"),
        )

        copy = self.root / "copy" / "octree.bin"
        self.assertTrue(self.store.get_file("converted/pc_1/octree.bin", copy))
        self.assertEqual(source.read_bytes(), copy.read_bytes())
        self.assertFalse(self.store.get_file("converted/pc_1/missing", self.root / "missing"))

        self.store.delete(list(self.store.list("")))
        self.assertEqual({}, self.store.list(""))


if __name__ == "__main__":
    unittest.main()
