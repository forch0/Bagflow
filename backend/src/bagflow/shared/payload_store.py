"""Raw payload store (spec 01, ADR-009): object bytes live outside the DB;
the raw_event row holds an object key. Filesystem backend for dev/test,
S3-compatible backend for MinIO/production."""

import hashlib
from pathlib import Path
from typing import Protocol

_store: "PayloadStore | None" = None


class PayloadStore(Protocol):
    async def put(self, key: str, data: bytes) -> str: ...  # returns object key
    async def get(self, key: str) -> bytes: ...


class FilesystemPayloadStore:
    def __init__(self, root: str) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)

    async def put(self, key: str, data: bytes) -> str:
        path = self._root / f"{key}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    async def get(self, key: str) -> bytes:
        return (self._root / f"{key}.json").read_bytes()


class S3PayloadStore:
    def __init__(self, endpoint: str, bucket: str, access_key: str, secret_key: str) -> None:
        import boto3  # lazy import

        self._bucket = bucket
        self._client = boto3.client(
            "s3", endpoint_url=endpoint,
            aws_access_key_id=access_key, aws_secret_access_key=secret_key,
        )
        try:
            self._client.head_bucket(Bucket=bucket)
        except Exception:
            self._client.create_bucket(Bucket=bucket)

    async def put(self, key: str, data: bytes) -> str:
        self._client.put_object(Bucket=self._bucket, Key=key, Body=data)
        return key

    async def get(self, key: str) -> bytes:
        return self._client.get_object(Bucket=self._bucket, Key=key)["Body"].read()


def object_key(source_system_id: str, source_event_id: str, payload: bytes) -> str:
    digest = hashlib.sha256(payload).hexdigest()[:16]
    safe_event = "".join(c if c.isalnum() or c in "-_" else "_" for c in source_event_id)[:64]
    return f"{source_system_id}/{safe_event}-{digest}"


def init_payload_store(backend: str, *, payload_dir: str = "var/raw-payloads",
                       s3_endpoint: str = "", s3_bucket: str = "",
                       s3_access_key: str = "", s3_secret_key: str = "") -> PayloadStore:
    global _store
    if backend == "s3":
        _store = S3PayloadStore(s3_endpoint, s3_bucket, s3_access_key, s3_secret_key)
    else:
        _store = FilesystemPayloadStore(payload_dir)
    return _store


def get_payload_store() -> PayloadStore:
    assert _store is not None, "init_payload_store() has not been called"
    return _store
