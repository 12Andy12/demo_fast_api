import logging
from typing import Annotated, Protocol

from fastapi import Depends, Request
from faststream.rabbit import ExchangeType, QueueType, RabbitBroker, RabbitExchange, RabbitQueue
from pydantic import BaseModel, ConfigDict

from fast_api.clients.mail_constants import (
    DEAD_LETTER_STRATEGY,
    DELIVERY_LIMIT,
    MAIL_DLQ,
    MAIL_DLX,
    MAIL_QUEUE,
)

logger = logging.getLogger("fast_api.mail")


class MailPublishError(Exception):
    """Брокер не принял письмо."""


class OutgoingMail(BaseModel):
    model_config = ConfigDict(frozen=True)

    to: str
    template: str
    context: dict[str, str]


class MailPublisher(Protocol):
    async def publish(self, message: OutgoingMail) -> None: ...


def get_mail(request: Request) -> MailPublisher:
    return request.app.state.mail


MailDep = Annotated[MailPublisher, Depends(get_mail)]


class FastStreamMailPublisher:
    """Кладёт JSON в очередь mail.send. Воркер demo_mail его забирает."""

    def __init__(self, url: str) -> None:
        self._broker = RabbitBroker(url, logger=logger)
        self._work = RabbitQueue(
            MAIL_QUEUE,
            queue_type=QueueType.QUORUM,
            durable=True,
            arguments={
                "x-delivery-limit": DELIVERY_LIMIT,
                "x-dead-letter-exchange": MAIL_DLX,
                "x-dead-letter-strategy": DEAD_LETTER_STRATEGY,
            },
        )
        self._dead = RabbitExchange(MAIL_DLX, type=ExchangeType.FANOUT, durable=True)
        self._dead_letters = RabbitQueue(MAIL_DLQ, durable=True)

    async def connect(self) -> None:
        await self._broker.start()
        # Те же аргументы, что объявляет воркер demo_mail. Иначе RabbitMQ отвергнет очередь.
        exchange = await self._broker.declare_exchange(self._dead)
        dead = await self._broker.declare_queue(self._dead_letters)
        await dead.bind(exchange)
        await self._broker.declare_queue(self._work)

    async def publish(self, message: OutgoingMail) -> None:
        try:
            await self._broker.publish(
                {"to": message.to, "template": message.template, "context": message.context},
                queue=self._work,
                persist=True,
            )
        except Exception as exc:
            raise MailPublishError("не удалось поставить письмо в очередь") from exc
        logger.info("Письмо %s поставлено в очередь для %s", message.template, message.to)

    async def close(self) -> None:
        await self._broker.stop()
