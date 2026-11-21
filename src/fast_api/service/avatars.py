from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.clients.s3_storage import S3ObjectNotFound, S3Storage, S3StorageError
from fast_api.repository import users as repository_users
from fast_api.repository.models.user import User
from fast_api.service.errors import AvatarNotFound, InvalidAvatar, StorageUnavailable
from fast_api.utils.config import settings
from fast_api.utils.log_manager import logger

MAX_AVATAR_BYTES = 5 * 1024 * 1024

_SIGNATURES: tuple[tuple[bytes, str, str], ...] = (
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"GIF87a", "image/gif", "gif"),
    (b"GIF89a", "image/gif", "gif"),
)


def public_avatar_url(avatar_key: str | None) -> str | None:
    if not avatar_key:
        return None
    base = settings().S3_PUBLIC_URL.rstrip("/")
    return f"{base}/{settings().S3_BUCKET_NAME}/{avatar_key}"


def detect_image(data: bytes) -> tuple[str, str] | None:
    for magic, content_type, extension in _SIGNATURES:
        if data.startswith(magic):
            return content_type, extension
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    return None


async def upload_avatar(session: AsyncSession, storage: S3Storage, user: User, data: bytes) -> str:
    content_type, extension = _validated_image(data)
    key = f"avatars/{user.id}/{uuid4().hex}.{extension}"
    previous = user.avatar_key
    try:
        await storage.put_bytes(key, data, content_type)
    except S3StorageError as exc:
        logger.exception("Failed to upload avatar for user %s", user.id)
        raise StorageUnavailable() from exc

    await repository_users.set_avatar_key(session, user, key)
    await session.commit()

    if previous and previous != key:
        try:
            await storage.delete(previous)
        except S3StorageError:
            logger.warning("Failed to delete previous avatar %s", previous)

    url = public_avatar_url(key)
    if url is None:
        raise StorageUnavailable()
    return url


def get_avatar_url(user: User) -> str:
    url = public_avatar_url(user.avatar_key)
    if url is None:
        raise AvatarNotFound()
    return url


async def get_avatar(storage: S3Storage, user: User) -> tuple[bytes, str]:
    if not user.avatar_key:
        raise AvatarNotFound()
    try:
        return await storage.get_bytes(user.avatar_key)
    except S3ObjectNotFound as exc:
        raise AvatarNotFound() from exc
    except S3StorageError as exc:
        logger.exception("Failed to download avatar for user %s", user.id)
        raise StorageUnavailable() from exc


async def delete_avatar(session: AsyncSession, storage: S3Storage, user: User) -> None:
    if not user.avatar_key:
        raise AvatarNotFound()
    key = user.avatar_key
    await repository_users.set_avatar_key(session, user, None)
    await session.commit()
    try:
        await storage.delete(key)
    except S3StorageError:
        logger.warning("Failed to delete avatar object %s", key)


def _validated_image(data: bytes) -> tuple[str, str]:
    if not data:
        raise InvalidAvatar("Файл пустой")
    if len(data) > MAX_AVATAR_BYTES:
        raise InvalidAvatar("Аватар должен быть не больше 5 МБ")
    detected = detect_image(data)
    if detected is None:
        raise InvalidAvatar("Допустимы только изображения JPEG, PNG, WEBP и GIF")
    return detected
