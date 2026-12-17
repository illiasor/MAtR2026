import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import client_ip, get_claims, get_events, get_redis, require_admin
from app.core.events import EventPublisher
from app.db.session import get_db
from app.models import User
from app.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    RoleUpdate,
    TokenPair,
    UserOut,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(
    data: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    events: EventPublisher = Depends(get_events),
):
    user = await auth_service.register(db, data, client_ip(request), events)
    return auth_service.user_out(user)

@router.post("/login", response_model=TokenPair)
async def login(
    data: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
):
    return await auth_service.login(
        db,
        redis,
        data.email,
        data.password,
        client_ip(request),
        request.headers.get("user-agent"),
    )

@router.post("/refresh", response_model=TokenPair)
async def refresh(
    data: RefreshRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
):
    return await auth_service.refresh(db, redis, data.refresh_token, client_ip(request))

@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    claims: dict = Depends(get_claims),
    db: AsyncSession = Depends(get_db),
    redis: Redis = Depends(get_redis),
):
    await auth_service.logout(db, redis, claims, client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)

@router.get("/me", response_model=UserOut)
async def me(claims: dict = Depends(get_claims), db: AsyncSession = Depends(get_db)):
    user = await db.get(User, uuid.UUID(claims["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found or inactive")
    return auth_service.user_out(user)

@router.patch("/users/{user_id}/role", response_model=UserOut)
async def change_role(
    user_id: uuid.UUID,
    data: RoleUpdate,
    request: Request,
    admin: dict = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    user = await auth_service.change_role(
        db, user_id, data.role, uuid.UUID(admin["sub"]), client_ip(request)
    )
    return auth_service.user_out(user)
