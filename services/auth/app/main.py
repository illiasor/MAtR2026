from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis

from app.api import internal, public
from app.core.config import settings
from app.core.events import EventPublisher

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
    app.state.events = EventPublisher(settings.rabbitmq_url, settings.events_exchange)
    await app.state.events.connect()
    yield
    await app.state.events.close()
    await app.state.redis.aclose()

app = FastAPI(title="SunSub Auth Service", version="1.0.0", lifespan=lifespan)
app.include_router(public.router)
app.include_router(internal.router)

@app.get("/health", tags=["ops"])
async def health() -> dict:
    return {"status": "ok"}
