from typing import Any

import aioboto3
from botocore.config import Config
from botocore.exceptions import ClientError

from fast_api.utils.config import settings


class S3StorageError(Exception):
    pass


class S3ObjectNotFound(S3StorageError):
    pass


class S3Storage:
    def __init__(self, endpoint_url: str, access_key: str, secret_key: str, bucket: str) -> None:
        self._bucket = bucket
        self._client_cm = aioboto3.Session().client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="us-east-1",
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )
        self._client = None

    @classmethod
    def from_settings(cls) -> "S3Storage":
        current = settings()
        return cls(
            endpoint_url=current.S3_ENDPOINT_URL,
            access_key=current.S3_ACCESS_KEY.get_secret_value(),
            secret_key=current.S3_SECRET_KEY.get_secret_value(),
            bucket=current.S3_BUCKET_NAME,
        )

    async def connect(self) -> None:
        self._client = await self._client_cm.__aenter__()

    async def close(self) -> None:
        await self._client_cm.__aexit__(None, None, None)
        self._client = None

    def _client_or_raise(self) -> Any:
        if self._client is None:
            raise S3StorageError("S3 client is not connected")
        return self._client

    async def put_bytes(self, key: str, body: bytes, content_type: str) -> None:
        client = self._client_or_raise()
        try:
            await client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=body,
                ContentType=content_type,
                CacheControl="public, max-age=31536000, immutable",
            )
        except ClientError as exc:
            raise S3StorageError from exc

    async def get_bytes(self, key: str) -> tuple[bytes, str]:
        client = self._client_or_raise()
        try:
            response = await client.get_object(Bucket=self._bucket, Key=key)
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in {"NoSuchKey", "404", "NotFound"}:
                raise S3ObjectNotFound from exc
            raise S3StorageError from exc
        data = await response["Body"].read()
        content_type = response.get("ContentType") or "application/octet-stream"
        return data, content_type

    async def delete(self, key: str) -> None:
        client = self._client_or_raise()
        try:
            await client.delete_object(Bucket=self._bucket, Key=key)
        except ClientError as exc:
            raise S3StorageError from exc
