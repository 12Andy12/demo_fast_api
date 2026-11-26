import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.repository import chat as repository_chat
from fast_api.repository import users as repository_users
from fast_api.repository.models.chat import MESSAGE_BODY_MAX_LENGTH, Message
from fast_api.repository.models.user import User
from fast_api.schemas.chat import ConversationSummary
from fast_api.service.errors import (
    ChatWithSelf,
    ConversationNotFound,
    EmptyMessage,
    MessageNotFound,
    MessageTooLong,
    PeerNotFound,
)
from fast_api.utils.log_manager import logger


async def open_conversation(session: AsyncSession, user: User, login: str) -> ConversationSummary:
    peer = await repository_users.get_user_by_username(session, login)
    if peer is None:
        raise PeerNotFound()
    if peer.id == user.id:
        raise ChatWithSelf()

    user_low, user_high = repository_chat.ordered_pair(user.id, peer.id)
    existing = await repository_chat.get_by_pair(session, user_low, user_high)
    if existing is not None:
        return await _summary_for(session, existing.id, user.id)

    conversation_id = uuid.uuid4()
    try:
        await repository_chat.add_conversation(
            session,
            conversation_id,
            user_low,
            user_high,
            datetime.now(UTC),
        )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await repository_chat.get_by_pair(session, user_low, user_high)
        if existing is None:
            raise
        return await _summary_for(session, existing.id, user.id)

    logger.info("Opened conversation %s between %s and %s", conversation_id, user.login, peer.login)
    return await _summary_for(session, conversation_id, user.id)


async def list_conversations(session: AsyncSession, user: User) -> list[ConversationSummary]:
    return await repository_chat.list_summaries(session, user.id)


async def list_messages(
    session: AsyncSession,
    user: User,
    conversation_id: uuid.UUID,
    limit: int,
    before: int | None,
) -> list[Message]:
    member = await repository_chat.get_member(session, conversation_id, user.id)
    if member is None:
        raise ConversationNotFound()
    return await repository_chat.list_messages(session, conversation_id, limit, before)


async def send_message(
    session: AsyncSession,
    user: User,
    conversation_id: uuid.UUID,
    client_msg_id: uuid.UUID,
    body: str,
) -> tuple[Message, list[uuid.UUID]]:
    text = _require_body(body)
    member = await repository_chat.get_member(session, conversation_id, user.id)
    if member is None:
        raise ConversationNotFound()

    recipients = await repository_chat.member_user_ids(session, conversation_id)
    existing = await repository_chat.get_by_client_message(session, user.id, client_msg_id)
    if existing is not None:
        # Повтор с тем же client_msg_id не создаёт вторую строку и не пишет её в чужой диалог.
        if existing.conversation_id != conversation_id:
            recipients = await repository_chat.member_user_ids(session, existing.conversation_id)
        return existing, recipients

    try:
        message = await repository_chat.add_message(
            session,
            conversation_id,
            user.id,
            text,
            client_msg_id,
            datetime.now(UTC),
        )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await repository_chat.get_by_client_message(session, user.id, client_msg_id)
        if existing is None:
            raise
        return existing, recipients
    return message, recipients


async def mark_read(
    session: AsyncSession,
    user: User,
    conversation_id: uuid.UUID,
    message_id: int,
) -> tuple[int, list[uuid.UUID]] | None:
    member = await repository_chat.get_member(session, conversation_id, user.id)
    if member is None:
        raise ConversationNotFound()
    message = await repository_chat.get_message(session, conversation_id, message_id)
    if message is None:
        raise MessageNotFound()

    current = member.last_read_message_id or 0
    recipients = await repository_chat.member_user_ids(session, conversation_id)
    if message_id <= current:
        return None
    member.last_read_message_id = message_id
    await session.commit()
    return message_id, recipients


def message_payload(message: Message) -> dict[str, object]:
    created_at = message.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    return {
        "id": message.id,
        "conversation_id": str(message.conversation_id),
        "sender_id": str(message.sender_id),
        "body": message.body,
        "client_msg_id": str(message.client_msg_id),
        "created_at": created_at.isoformat(),
    }


def _require_body(body: str) -> str:
    text = body.strip()
    if not text:
        raise EmptyMessage()
    if len(text) > MESSAGE_BODY_MAX_LENGTH:
        raise MessageTooLong()
    return text


async def _summary_for(session: AsyncSession, conversation_id: uuid.UUID, user_id: uuid.UUID) -> ConversationSummary:
    summaries = await repository_chat.list_summaries(session, user_id)
    for summary in summaries:
        if summary.id == conversation_id:
            return summary
    raise ConversationNotFound()
