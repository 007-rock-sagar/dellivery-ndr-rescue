import json
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy import select
from app.config import get_settings
from app.models import Base, BrandConfig

DEFAULT_BRANDS = [
    "Wakefit",
    "Plum",
    "boAt",
    "Sugar Cosmetics",
    "Mamaearth",
    "Bewakoof",
    "Lenskart Lite",
    "Bombay Shaving Co",
    "Snitch",
    "The Souled Store",
]

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        url = settings.normalized_database_url
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        _engine = create_async_engine(url, echo=False, connect_args=connect_args)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(), class_=AsyncSession, expire_on_commit=False
        )
    return _session_factory


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def init_db() -> None:
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = get_session_factory()
    async with factory() as session:
        for brand in DEFAULT_BRANDS:
            existing = await session.get(BrandConfig, brand)
            if not existing:
                session.add(
                    BrandConfig(
                        brand=brand,
                        tone="warm, helpful, concise",
                        allowed_actions_json=json.dumps(
                            ["reattempt", "address_update", "prepaid", "rto"]
                        ),
                        allowed_languages_json=json.dumps(
                            ["en", "hinglish", "hi", "ta"]
                        ),
                        allow_cod_to_prepaid=True,
                    )
                )
        await session.commit()
