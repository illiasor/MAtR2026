import time
import uuid

import httpx
import jwt
import pytest

from app.core.config import settings
from app.db.session import get_db
from app.main import app

@pytest.fixture
async def client(session_factory, monkeypatch):
    async def override():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_db] = override
    monkeypatch.setattr(settings, "telegram_bot_token", "123:abc")
    monkeypatch.setattr(settings, "telegram_bot_username", "sunsub_bot")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c
    app.dependency_overrides.clear()

def auth(user_id):
    token = jwt.encode(
        {"sub": str(user_id), "email": "me@x.ua", "role": "regular", "exp": int(time.time()) + 600},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return {"Authorization": f"Bearer {token}"}

async def test_preferences_and_telegram_link(client, session_factory):
    uid = uuid.uuid4()
    h = auth(uid)

    r = await client.get("/api/v1/notifications/preferences", headers=h)
    assert r.status_code == 200
    assert r.json()["email"] == "me@x.ua" and r.json()["telegram_linked"] is False

    r = await client.put("/api/v1/notifications/preferences", headers=h, json={"days_before": [1, 7, 7], "notify_limits": False})
    assert r.json()["days_before"] == [7, 1] and r.json()["notify_limits"] is False

    r = await client.put("/api/v1/notifications/preferences", headers=h, json={"days_before": [99]})
    assert r.status_code == 422

    r = await client.post("/api/v1/notifications/telegram/link", headers=h)
    token = r.json()["token"]
    assert r.json()["url"] == f"https://t.me/sunsub_bot?start={token}"

    from app.services.telegram_bot import link_chat
    async with session_factory() as s:
        assert await link_chat(s, token, 4242, "neo") is True
        assert await link_chat(s, token, 4242, "neo") is False
    r = await client.get("/api/v1/notifications/preferences", headers=h)
    assert r.json()["telegram_linked"] is True and r.json()["telegram_username"] == "neo"

async def test_requires_auth(client):
    assert (await client.get("/api/v1/notifications/preferences")).status_code == 401
