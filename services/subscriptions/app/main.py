from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from app.api.endpoints import router as subscriptions_router, set_publisher
from app.core.config import settings
from app.core.events import EventPublisher
from app.db.session import init_models

publisher = EventPublisher(url=settings.rabbitmq_url, exchange_name=settings.events_exchange)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up Subscriptions Service...")
    try:
        await init_models()
        logger.info("Database tables initialized successfully")
    except Exception as e:
        logger.error(f"Failed to auto-init DB: {e}")

    await publisher.connect()
    set_publisher(publisher)
    yield
    logger.info("Shutting down Subscriptions Service...")
    await publisher.close()

app = FastAPI(
    title="SunSub Subscriptions Service",
    description="Сервіс управління підписками та регулярними витратами",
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

app.include_router(subscriptions_router, prefix="/api/v1")

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": settings.service_name,
        "port": settings.port,
    }

