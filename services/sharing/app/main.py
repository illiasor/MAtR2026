from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from app.api.endpoints import router as sharing_router
from app.core.config import settings
from app.db.session import init_models
from app.services.sharing_service import GroupNotFound, PermissionDenied, ResourceNotFound

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting up Sharing Service...")
    try:
        await init_models()
        logger.info("Database tables initialized successfully")
    except Exception as e:
        logger.error(f"Failed to auto-init DB: {e}")
    yield
    logger.info("Shutting down Sharing Service...")

app = FastAPI(
    title="SunSub Sharing Service",
    description="Сервіс спільного доступу до підписок",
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

@app.exception_handler(GroupNotFound)
async def _group_not_found(_: Request, __: GroupNotFound):
    return JSONResponse(status_code=404, content={"detail": "Group not found or access denied"})

@app.exception_handler(PermissionDenied)
async def _permission_denied(_: Request, exc: PermissionDenied):
    return JSONResponse(status_code=403, content={"detail": exc.detail})

@app.exception_handler(ResourceNotFound)
async def _resource_not_found(_: Request, exc: ResourceNotFound):
    return JSONResponse(status_code=404, content={"detail": exc.detail})

app.include_router(sharing_router, prefix="/api/v1")

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": settings.service_name,
        "port": settings.port,
    }

