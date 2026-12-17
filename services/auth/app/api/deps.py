import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis

from app.core.events import EventPublisher
from app.core.security import decode_access_token
from app.services import token_service

bearer_scheme = HTTPBearer(auto_error=False)

def get_redis(request: Request) -> Redis:
    return request.app.state.redis

def get_events(request: Request) -> EventPublisher:
    return request.app.state.events

def client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    return request.client.host if request.client else None

def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"}
    )

async def get_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    redis: Redis = Depends(get_redis),
) -> dict:

    if credentials is None or not credentials.credentials:
        raise _unauthorized()
    token = credentials.credentials
    try:
        claims = decode_access_token(token)
    except jwt.PyJWTError:
        raise _unauthorized("Invalid or expired token") from None
    if claims.get("type") != "access":
        raise _unauthorized("Invalid token type")
    if await token_service.is_revoked(redis, claims["jti"], claims.get("sid")):
        raise _unauthorized("Token revoked")
    return claims

async def require_admin(claims: dict = Depends(get_claims)) -> dict:
    if claims.get("role") != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin role required")
    return claims
