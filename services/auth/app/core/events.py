"""Публікація подій у RabbitMQ (exchange sub.events). Best-effort: збій брокера не валить запит."""

import json
from datetime import UTC, datetime

import aio_pika
from loguru import logger

class EventPublisher:
    def __init__(self, url: str, exchange_name: str):
        self.url = url
        self.exchange_name = exchange_name
        self._connection: aio_pika.abc.AbstractRobustConnection | None = None
        self._exchange: aio_pika.abc.AbstractExchange | None = None

    async def connect(self) -> None:
        try:
            self._connection = await aio_pika.connect_robust(self.url)
            channel = await self._connection.channel()
            self._exchange = await channel.declare_exchange(
                self.exchange_name, aio_pika.ExchangeType.DIRECT, durable=True
            )
            logger.info("RabbitMQ connected, exchange={}", self.exchange_name)
        except Exception:
            logger.exception("RabbitMQ unavailable, events will be dropped")
            self._exchange = None

    async def publish(self, routing_key: str, payload: dict) -> None:
        if self._exchange is None:
            logger.warning("Event {} dropped: broker not connected", routing_key)
            return
        body = {"event": routing_key, "occurred_at": datetime.now(UTC).isoformat(), **payload}
        try:
            await self._exchange.publish(
                aio_pika.Message(
                    json.dumps(body).encode(),
                    content_type="application/json",
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                ),
                routing_key=routing_key,
            )
        except Exception:
            logger.exception("Failed to publish {}", routing_key)

    async def close(self) -> None:
        if self._connection:
            await self._connection.close()
