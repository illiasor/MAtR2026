import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.config import settings
from app.core.events import EventPublisher
from app.models import AuditAuthLog, Role, User, UserSession
from app.schemas.auth import RegisterRequest, TokenPair, UserOut
from app.services import token_service

INVALID_CREDENTIALS = HTTPException(
    status.HTTP_401_UNAUTHORIZED,
    "Invalid credentials",
    headers={"WWW-Authenticate": "Bearer"},
)

def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)

def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.role_name,
        is_active=user.is_active,
        created_at=user.created_at,
    )

def _audit(db: AsyncSession, event: str, ip: str | None, user_id: uuid.UUID | None) -> None:
    db.add(AuditAuthLog(user_id=user_id, ip_address=ip, event_type=event))

async def _get_role(db: AsyncSession, name: str) -> Role:
    role = await db.scalar(select(Role).where(Role.role_name == name))
    if role is None:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, f"Role '{name}' not seeded")
    return role

def _token_pair(user: User, session_id: uuid.UUID, refresh_secret: str) -> TokenPair:
    access, _ = security.create_access_token(
        user_id=user.id, email=user.email, full_name=user.full_name, role=user.role.role_name, session_id=session_id
    )
    return TokenPair(
        access_token=access,
        refresh_token=security.build_refresh_token(session_id, refresh_secret),
        expires_in=settings.access_token_ttl_minutes * 60,
    )

async def register(
    db: AsyncSession, data: RegisterRequest, ip: str | None, events: EventPublisher
) -> User:
    email = data.email.lower()
    if await db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")

    role = await _get_role(db, settings.default_role)
    password_hash = await asyncio.to_thread(security.hash_password, data.password)
    user = User(
        email=email, password_hash=password_hash, full_name=data.full_name.strip(), role=role
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered") from None
    _audit(db, "register", ip, user.id)
    await db.commit()

    await events.publish(
        "user.registered",
        {"user_id": str(user.id), "email": user.email, "full_name": user.full_name},
    )
    return user

async def login(
    db: AsyncSession,
    redis: Redis,
    email: str,
    password: str,
    ip: str | None,
    user_agent: str | None,
) -> TokenPair:
    email = email.lower()
    attempts_key = f"login:{ip}:{email}"
    attempts = await redis.get(attempts_key)
    if attempts is not None and int(attempts) >= settings.login_max_attempts:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many login attempts")

    user = await db.scalar(select(User).where(User.email == email))
    hash_to_check = user.password_hash if user else security.DUMMY_HASH
    password_ok = await asyncio.to_thread(security.verify_password, hash_to_check, password)

    if user is None or not password_ok or not user.is_active:
        pipe = redis.pipeline()
        pipe.incr(attempts_key)
        pipe.expire(attempts_key, settings.login_window_seconds)
        await pipe.execute()
        _audit(db, "login_failed", ip, user.id if user else None)
        await db.commit()
        raise INVALID_CREDENTIALS

    await redis.delete(attempts_key)

    secret, secret_hash = security.new_refresh_secret()
    session = UserSession(
        user_id=user.id,
        refresh_token_hash=secret_hash,
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days),
        user_agent=(user_agent or "")[:255] or None,
    )
    db.add(session)
    _audit(db, "login_success", ip, user.id)
    await db.commit()
    return _token_pair(user, session.session_id, secret)

async def refresh(db: AsyncSession, redis: Redis, refresh_token: str, ip: str | None) -> TokenPair:
    try:
        session_id, secret = security.parse_refresh_token(refresh_token)
    except ValueError:
        raise INVALID_CREDENTIALS from None

    session = await db.get(UserSession, session_id, with_for_update=True)
    if session is None or session.revoked or _aware(session.expires_at) < datetime.now(UTC):
        raise INVALID_CREDENTIALS

    if not security.refresh_secret_matches(session.refresh_token_hash, secret):
        session.revoked = True
        _audit(db, "refresh_reuse_detected", ip, session.user_id)
        await db.commit()
        await token_service.revoke_session_marker(redis, str(session.session_id))
        raise INVALID_CREDENTIALS

    user = await db.get(User, session.user_id)
    if user is None or not user.is_active:
        session.revoked = True
        await db.commit()
        raise INVALID_CREDENTIALS

    new_secret, new_hash = security.new_refresh_secret()
    session.refresh_token_hash = new_hash
    session.expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days)
    await db.commit()
    return _token_pair(user, session.session_id, new_secret)

async def logout(db: AsyncSession, redis: Redis, claims: dict, ip: str | None) -> None:
    user_id = uuid.UUID(claims["sub"])
    sid = claims.get("sid")
    if sid:
        session = await db.get(UserSession, uuid.UUID(sid))
        if session is not None:
            session.revoked = True
        await token_service.revoke_session_marker(redis, sid)
    await token_service.blacklist_jti(redis, claims["jti"], claims["exp"])
    _audit(db, "logout", ip, user_id)
    await db.commit()

async def change_role(
    db: AsyncSession, target_id: uuid.UUID, role_name: str, admin_id: uuid.UUID, ip: str | None
) -> User:
    user = await db.get(User, target_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    user.role = await _get_role(db, role_name)
    _audit(db, "role_changed", ip, target_id)
    await db.commit()
    return user
