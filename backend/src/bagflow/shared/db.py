"""Async SQLAlchemy engine/session setup and model registry."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None

_MODEL_MODULES = (
    "bagflow.modules.identity.models",
    "bagflow.modules.flights.models",
    "bagflow.modules.integrations.models",
    "bagflow.modules.ingestion.models",
    "bagflow.modules.journey.models",
    "bagflow.modules.risk.models",
    "bagflow.modules.cases.models",
    "bagflow.modules.system.models",
)


def import_all_models() -> None:
    """Import every module that declares ORM models (for metadata/Alembic)."""
    import importlib

    for name in _MODEL_MODULES:
        importlib.import_module(name)


def init_engine(
    database_url: str, *, echo: bool = False, in_memory_shared: bool = False
) -> AsyncEngine:
    """Create the global engine/session factory.

    in_memory_shared: keep a single shared SQLite in-memory connection
    (StaticPool) so multiple sessions see the same test database.
    """
    global _engine, _session_factory
    kwargs: dict = {"echo": echo, "pool_pre_ping": True}
    if database_url.startswith("sqlite"):
        kwargs["pool_pre_ping"] = False
        if in_memory_shared:
            from sqlalchemy.pool import StaticPool

            kwargs["poolclass"] = StaticPool
            kwargs["connect_args"] = {"check_same_thread": False}
    _engine = create_async_engine(database_url, **kwargs)
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_engine() -> AsyncEngine:
    assert _engine is not None, "init_engine() has not been called"
    return _engine


async def create_schema() -> None:
    import_all_models()
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def drop_schema() -> None:
    import_all_models()
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    assert _session_factory is not None, "init_engine() has not been called"
    async with _session_factory() as session:
        yield session


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency."""
    async with session_scope() as session:
        yield session
