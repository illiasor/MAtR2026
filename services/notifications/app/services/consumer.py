import asyncio
import json

import aio_pika
from loguru import logger

from app.core.config import settings
from app.db.session import async_session
from app.services.handlers import ROUTING_KEYS, handle_event

async def _connect_and_consume() -> None:
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=20)
        exchange = await channel.declare_exchange(settings.events_exchange, aio_pika.ExchangeType.DIRECT, durable=True)
        queue = await channel.declare_queue(settings.events_queue, durable=True)
        for key in ROUTING_KEYS:
            await queue.bind(exchange, routing_key=key)
        logger.info("Consuming {} from exchange {}", settings.events_queue, settings.events_exchange)

        async with queue.iterator() as it:
            async for message in it:
                try:
                    payload = json.loads(message.body)
                    await handle_event(async_session, message.routing_key or payload.get("event", ""), payload)
                    await message.ack()
                except Exception:

                    logger.exception("Failed to handle event {}", message.routing_key)
                    await message.reject(requeue=False)

async def run_consumer() -> None:

    while True:
        try:
            await _connect_and_consume()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Consumer crashed, reconnecting in 5s")
            await asyncio.sleep(5)
