import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from app.api.endpoints import router
from app.core.config import settings
from app.services.consumer import run_consumer
from app.services.scheduler import run_dispatcher, run_scheduler
from app.services.telegram_bot import run_bot

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting Notifications Service...")
    tasks = [
        asyncio.create_task(run_consumer(), name="events-consumer"),
        asyncio.create_task(run_scheduler(), name="payment-scheduler"),
        asyncio.create_task(run_dispatcher(), name="dispatcher"),
        asyncio.create_task(run_bot(), name="telegram-bot"),
    ]
    yield
    logger.info("Shutting down Notifications Service...")
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

app = FastAPI(
    title="SunSub Notifications Service",
    description="Сповіщення про скоре списання та перевищення ліміту (Telegram + email)",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api/v1")

@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": settings.service_name, "port": settings.port}
