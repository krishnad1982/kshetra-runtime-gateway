"""Tests for Redis-backed rate limiter and evaluator integration."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from kshetra.evaluator import PolicyEvaluator, _RedisRateLimiter


def _make_redis_pipeline(card_result: int) -> MagicMock:
    """Mock a Redis pipeline that returns card_result for ZCARD."""
    pipe = AsyncMock()
    pipe.zremrangebyscore = MagicMock()
    pipe.zcard = MagicMock()
    pipe.zadd = MagicMock()
    pipe.expire = MagicMock()
    # pipeline executes: [zremrangebyscore, zcard, zadd, expire]
    pipe.execute = AsyncMock(return_value=[0, card_result, 1, True])
    pipe.__aenter__ = AsyncMock(return_value=pipe)
    pipe.__aexit__ = AsyncMock(return_value=False)
    return pipe


@pytest.mark.asyncio
async def test_within_limit_returns_true():
    redis = MagicMock()
    redis.pipeline = MagicMock(return_value=_make_redis_pipeline(card_result=3))
    limiter = _RedisRateLimiter(redis)
    assert await limiter.is_within_limit("agent-1", max_per_minute=10) is True


@pytest.mark.asyncio
async def test_exceeds_limit_returns_false():
    redis = MagicMock()
    redis.pipeline = MagicMock(return_value=_make_redis_pipeline(card_result=10))
    limiter = _RedisRateLimiter(redis)
    assert await limiter.is_within_limit("agent-1", max_per_minute=10) is False


@pytest.mark.asyncio
async def test_fallback_to_memory_when_no_redis(tmp_path):
    evaluator = PolicyEvaluator(str(tmp_path), redis_client=None)
    assert evaluator._redis_rate_limiter is None
    # Rate limit check should use in-memory limiter (no error)
    within = await evaluator._check_rate_limit("agent-x", 100)
    assert within is True


@pytest.mark.asyncio
async def test_evaluator_uses_redis_rate_limiter_when_wired(tmp_path):
    redis = MagicMock()
    redis.pipeline = MagicMock(return_value=_make_redis_pipeline(card_result=5))
    evaluator = PolicyEvaluator(str(tmp_path), redis_client=redis)
    assert evaluator._redis_rate_limiter is not None
    # With count=5 and max=10, should be within limit
    within = await evaluator._check_rate_limit("agent-x", 10)
    assert within is True
