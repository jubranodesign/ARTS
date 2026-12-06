"""Session advisory lock so two graph runs cannot share one thread_id at once."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from psycopg import AsyncConnection

from shared.rag_config import get_database_url

logger = logging.getLogger(__name__)

_LOCK_SQL = "SELECT pg_try_advisory_lock(hashtext(%s))"
_UNLOCK_SQL = "SELECT pg_advisory_unlock(hashtext(%s))"


class ThreadBusyError(RuntimeError):
    """Another live run already holds this thread_id."""

    def __init__(self, thread_id: str) -> None:
        self.thread_id = thread_id
        super().__init__(f"Graph thread {thread_id} is already running")


def thread_lock_key(thread_id: str) -> str:
    return f"arts-graph-thread:{thread_id}"


@asynccontextmanager
async def hold_thread_lock(thread_id: str) -> AsyncIterator[None]:
    """Hold a session lock until the run finishes. Connection close releases it too."""
    key = thread_lock_key(thread_id)
    conn = await AsyncConnection.connect(
        _psycopg_url(get_database_url()),
        autocommit=True,
    )
    try:
        cursor = await conn.execute(_LOCK_SQL, (key,))
        row = await cursor.fetchone()
        if not row or not row[0]:
            raise ThreadBusyError(thread_id)
        try:
            yield
        finally:
            try:
                await conn.execute(_UNLOCK_SQL, (key,))
            except Exception:
                logger.warning("Failed to unlock graph thread %s", thread_id, exc_info=True)
    finally:
        await conn.close()


def _psycopg_url(url: str) -> str:
    if url.startswith("postgresql+psycopg://"):
        return "postgresql://" + url[len("postgresql+psycopg://") :]
    return url
