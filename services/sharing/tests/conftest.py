import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.session import Base, get_db
from app.main import app

@pytest.fixture
async def client(monkeypatch):
    async def _rates():
        return {"UAH": 1.0, "USD": 40.0, "EUR": 45.0}

    monkeypatch.setattr("app.api.endpoints.get_exchange_rates", _rates)

    engine = create_async_engine(
        "sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
    await engine.dispose()

class User:
    def __init__(self, name: str):
        self.id = uuid.uuid4()
        self.email = f"{name}@example.com"
        token = jwt.encode(
            {
                "sub": str(self.id),
                "email": self.email,
                "role": "regular",
                "exp": int((datetime.now(UTC) + timedelta(minutes=15)).timestamp()),
            },
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
        self.headers = {"Authorization": f"Bearer {token}"}

@pytest.fixture
def owner():
    return User("owner")

@pytest.fixture
def alice():
    return User("alice")

@pytest.fixture
def bob():
    return User("bob")

SUB = {
    "subscription_id": str(uuid.uuid4()),
    "subscription_title": "Netflix",
    "total_price": 300,
    "currency": "UAH",
}
