import uuid
from datetime import datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from fast_api.repository.models.chat import Conversation, ConversationMember, Message
from fast_api.repository.models.user import User
from fast_api.schemas.chat import ConversationSummary, MessageResponse


def ordered_pair(left: uuid.UUID, right: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    if left.int <= right.int:
        return left, right
    return right, left


async def get_by_pair(
    session: AsyncSession,
    user_low: uuid.UUID,
    user_high: uuid.UUID,
) -> Conversation | None:
    return await session.scalar(
        select(Conversation).where(
            Conversation.user_low == user_low,
            Conversation.user_high == user_high,
        )
    )


async def add_conversation(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    user_low: uuid.UUID,
    user_high: uuid.UUID,
    created_at: datetime,
) -> Conversation:
    conversation = Conversation(
        id=conversation_id,
        user_low=user_low,
        user_high=user_high,
        created_at=created_at,
    )
    session.add(conversation)
    session.add(ConversationMember(conversation_id=conversation_id, user_id=user_low))
    session.add(ConversationMember(conversation_id=conversation_id, user_id=user_high))
    await session.flush()
    return conversation


async def get_member(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    user_id: uuid.UUID,
) -> ConversationMember | None:
    return await session.get(ConversationMember, (conversation_id, user_id))


async def member_user_ids(session: AsyncSession, conversation_id: uuid.UUID) -> list[uuid.UUID]:
    rows = await session.scalars(
        select(ConversationMember.user_id).where(ConversationMember.conversation_id == conversation_id)
    )
    return list(rows)


async def list_summaries(session: AsyncSession, user_id: uuid.UUID) -> list[ConversationSummary]:
    members = list(await session.scalars(select(ConversationMember).where(ConversationMember.user_id == user_id)))
    if not members:
        return []

    conversation_ids = [member.conversation_id for member in members]
    conversations = {
        row.id: row for row in await session.scalars(select(Conversation).where(Conversation.id.in_(conversation_ids)))
    }
    peer_ids = [_peer_id(conversations[member.conversation_id], user_id) for member in members]
    peers = {row.id: row for row in await session.scalars(select(User).where(User.id.in_(peer_ids)))}
    last_messages = await _last_messages(session, conversation_ids)
    unread = await _unread_counts(session, user_id, conversation_ids)

    members.sort(
        key=lambda member: _member_order(member.conversation_id, conversations, last_messages),
        reverse=True,
    )
    return [_summary(member, user_id, conversations, peers, last_messages, unread) for member in members]


async def list_messages(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    limit: int,
    before: int | None,
) -> list[Message]:
    statement = select(Message).where(Message.conversation_id == conversation_id)
    if before is not None:
        statement = statement.where(Message.id < before)
    rows = list(await session.scalars(statement.order_by(Message.id.desc()).limit(limit)))
    rows.reverse()
    return rows


async def get_message(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    message_id: int,
) -> Message | None:
    return await session.scalar(
        select(Message).where(Message.conversation_id == conversation_id, Message.id == message_id)
    )


async def get_by_client_message(
    session: AsyncSession,
    sender_id: uuid.UUID,
    client_msg_id: uuid.UUID,
) -> Message | None:
    return await session.scalar(
        select(Message).where(Message.sender_id == sender_id, Message.client_msg_id == client_msg_id)
    )


async def add_message(
    session: AsyncSession,
    conversation_id: uuid.UUID,
    sender_id: uuid.UUID,
    body: str,
    client_msg_id: uuid.UUID,
    created_at: datetime,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        sender_id=sender_id,
        body=body,
        client_msg_id=client_msg_id,
        created_at=created_at,
    )
    session.add(message)
    await session.flush()
    return message


def _peer_id(conversation: Conversation, user_id: uuid.UUID) -> uuid.UUID:
    if conversation.user_low == user_id:
        return conversation.user_high
    return conversation.user_low


def _summary(
    member: ConversationMember,
    user_id: uuid.UUID,
    conversations: dict[uuid.UUID, Conversation],
    peers: dict[uuid.UUID, User],
    last_messages: dict[uuid.UUID, Message],
    unread: dict[uuid.UUID, int],
) -> ConversationSummary:
    conversation = conversations[member.conversation_id]
    peer = peers[_peer_id(conversation, user_id)]
    last_message = last_messages.get(member.conversation_id)
    return ConversationSummary(
        id=conversation.id,
        peer_id=peer.id,
        peer_login=peer.login,
        last_message=MessageResponse.model_validate(last_message) if last_message is not None else None,
        unread_count=unread.get(member.conversation_id, 0),
        last_read_message_id=member.last_read_message_id,
    )


def _member_order(
    conversation_id: uuid.UUID,
    conversations: dict[uuid.UUID, Conversation],
    last_messages: dict[uuid.UUID, Message],
) -> tuple[int, datetime]:
    message = last_messages.get(conversation_id)
    message_id = message.id if message is not None else 0
    return message_id, conversations[conversation_id].created_at


async def _last_messages(session: AsyncSession, conversation_ids: list[uuid.UUID]) -> dict[uuid.UUID, Message]:
    latest = (
        select(Message.conversation_id, func.max(Message.id).label("max_id"))
        .where(Message.conversation_id.in_(conversation_ids))
        .group_by(Message.conversation_id)
        .subquery()
    )
    rows = await session.scalars(select(Message).join(latest, Message.id == latest.c.max_id))
    return {row.conversation_id: row for row in rows}


async def _unread_counts(
    session: AsyncSession,
    user_id: uuid.UUID,
    conversation_ids: list[uuid.UUID],
) -> dict[uuid.UUID, int]:
    # Свои сообщения не считаются непрочитанными: курсор двигает только чужая лента.
    statement = (
        select(Message.conversation_id, func.count())
        .join(
            ConversationMember,
            and_(
                ConversationMember.conversation_id == Message.conversation_id,
                ConversationMember.user_id == user_id,
            ),
        )
        .where(
            Message.conversation_id.in_(conversation_ids),
            Message.sender_id != user_id,
            or_(
                ConversationMember.last_read_message_id.is_(None),
                Message.id > ConversationMember.last_read_message_id,
            ),
        )
        .group_by(Message.conversation_id)
    )
    rows = await session.execute(statement)
    return {conversation_id: int(count) for conversation_id, count in rows.all()}
