"""Внутрішній ендпоінт для Traefik ForwardAuth. НЕ публікувати назовні через IngressRoute!"""

from urllib.parse import quote

from fastapi import APIRouter, Depends, Response

from app.api.deps import get_claims

router = APIRouter(prefix="/internal", tags=["internal"], include_in_schema=False)

@router.get("/verify")
async def verify(claims: dict = Depends(get_claims)) -> Response:
    return Response(
        status_code=200,
        headers={
            "X-User-Id": claims["sub"],
            "X-User-Role": claims.get("role", ""),
            "X-User-Email": quote(claims.get("email", ""), safe="@.+-_"),
        },
    )
