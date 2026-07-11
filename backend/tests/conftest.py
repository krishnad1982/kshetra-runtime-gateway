"""Shared fixtures for backend tests."""
from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from main import app


@pytest.fixture
def mock_conn():
    return AsyncMock()


@pytest.fixture
def mock_pg_pool(mock_conn):
    pool = MagicMock()

    @asynccontextmanager
    async def _acquire():
        yield mock_conn

    pool.acquire = _acquire
    return pool


@pytest.fixture
def mock_redis():
    r = AsyncMock()
    r.xread = AsyncMock(return_value=[])
    r.ping = AsyncMock(return_value=True)
    return r


@pytest.fixture
def client_with_db(mock_pg_pool, mock_redis, mock_conn):
    with TestClient(app) as c:
        app.state.pg_pool = mock_pg_pool
        app.state.redis = mock_redis
        yield c, mock_conn
    app.state.pg_pool = None
    app.state.redis = None


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c
