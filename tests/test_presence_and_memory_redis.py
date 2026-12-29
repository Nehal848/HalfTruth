"""Unit tests for apps/game/presence.py and _InMemoryRedisClient."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.game.models import GameSession, PlayerParticipant
from apps.game.presence import (
    _MEMORY_KV,
    _InMemoryRedisClient,
    build_players_presence,
    clear_connection,
    conn_key,
    decrement_connection,
    get_connection_count,
    increment_connection,
    is_participant_connected,
    refresh_connection,
    reset_redis_pools,
)


def test_in_memory_redis_client_operations() -> None:
    _MEMORY_KV.clear()
    cli = _InMemoryRedisClient()
    assert cli.ping() is True
    assert cli.close() is None

    # String/TTL/nx/exists/delete
    assert cli.get("k") is None
    assert cli.ttl("k") == -2
    assert cli.set("k", "v") is True
    assert cli.get("k") == "v"
    assert cli.ttl("k") == -1
    assert cli.set("k", "v2", nx=True) is False
    assert cli.setex("k2", 10, "val2") is True
    assert cli.exists("k", "k2", "missing") == 2
    assert cli.ttl("k2") >= 0
    assert cli.expire("missing", 10) is False
    assert cli.expire("k", 15) is True
    assert cli.ttl("k") >= 0
    assert cli.delete("k", "missing") == 1

    # Numeric
    assert cli.incr("cnt") == 1
    assert cli.incr("cnt", 4) == 5
    assert cli.decr("cnt", 2) == 3

    # Sets
    assert cli.scard("s") == 0
    assert cli.smembers("s") == set()
    assert cli.sadd("s", "a", "b") == 2
    assert cli.sadd("s", "b", "c") == 1
    assert cli.scard("s") == 3
    assert cli.smembers("s") == {"a", "b", "c"}
    assert cli.srem("s", "a", "z") == 1
    assert cli.srem("missing", "a") == 0

    # Lists
    assert cli.lrange("lst", 0, -1) == []
    assert cli.ltrim("lst", 0, 1) is True
    assert cli.lpush("lst", "one", "two", "three") == 3
    assert cli.lrange("lst", 0, -1) == ["three", "two", "one"]
    assert cli.ltrim("lst", 0, 1) is True
    assert cli.lrange("lst", 0, -1) == ["three", "two"]

    # Zsets
    assert cli.zadd("z", {"m1": 10.0, "m2": 20.0}) == 2
    assert cli.zadd("z", {"m3": 30.0}, xx=True) == 0
    assert cli.zadd("z", {"m1": 15.0}, xx=True) == 0
    assert cli.zrem("z", "m1", "missing") == 1
    assert cli.zrem("no_z", "m1") == 0

    # Pipeline + scan_iter
    pipe = cli.pipeline()
    pipe.set("pk:1", "a").set("pk:2", "b")
    assert pipe.execute() == [True, True]
    assert sorted(cli.scan_iter("pk:*")) == ["pk:1", "pk:2"]

    # Lua scripts: fixed window, token bucket, ws acquire, unsupported
    assert cli.eval("INCR TTL", 1, "fw:1", "60")[0] == 1
    assert cli.eval("INCR TTL", 1, "fw:1", "60")[0] == 2

    res1 = cli.eval("HMGET tokens", 1, "tb:1", "1", "0.5", "1", "100.0", "60")
    assert res1[0] == 1
    res2 = cli.eval("HMGET tokens", 1, "tb:1", "1", "0.5", "1", "100.1", "60")
    assert res2[0] == 0
    assert res2[2] >= 1

    acq1 = cli.eval("ZREMRANGEBYSCORE ZCARD", 1, "ws:1", "100", "200", "1", "c1", "60")
    assert acq1 == [1, 1]
    acq2 = cli.eval("ZREMRANGEBYSCORE ZCARD", 1, "ws:1", "100", "200", "1", "c2", "60")
    assert acq2 == [0, 1]

    with pytest.raises(NotImplementedError):
        cli.eval("UNKNOWN", 1, "x")


def test_in_memory_redis_expiration() -> None:
    _MEMORY_KV.clear()
    cli = _InMemoryRedisClient()
    cli.set("exp_key", "val", ex=0.0)
    assert cli.get("exp_key") is None
    assert cli.exists("exp_key") == 0


@pytest.mark.django_db
def test_presence_helpers_and_stale_detection(settings) -> None:
    settings.REDIS_URL = "memory://"
    _MEMORY_KV.clear()
    reset_redis_pools()

    session = GameSession.objects.create(
        room_code="PRES01",
        host_session_key="hk",
        mode=GameSession.Mode.THREE_PLAYER,
        status=GameSession.Status.WAITING,
    )
    now = timezone.now()
    p = PlayerParticipant.objects.create(
        session=session,
        session_key="hk",
        nickname="Alice",
        role="hacker",
        connected=True,
    )
    PlayerParticipant.objects.filter(pk=p.id).update(last_seen=now - timedelta(seconds=60))
    p.refresh_from_db()

    assert conn_key(p.id) == f"halftruth:conn:{p.id}"
    assert get_connection_count(p.id) == 0
    assert is_participant_connected(p, now=now) is False

    # Fresh last_seen keeps participant connected even with 0 Redis count
    p.last_seen = now
    assert is_participant_connected(p, now=now) is True

    # Redis count > 0 overrides stale last_seen
    p.last_seen = now - timedelta(seconds=60)
    assert increment_connection(p.id) == 1
    assert increment_connection(p.id) == 2
    assert get_connection_count(p.id) == 2
    assert is_participant_connected(p, now=now) is True

    refresh_connection(p.id)
    assert decrement_connection(p.id) == 1
    assert decrement_connection(p.id) == 0
    assert get_connection_count(p.id) == 0

    increment_connection(p.id)
    clear_connection(p.id)
    assert get_connection_count(p.id) == 0

    # Refresh recreates missing key
    refresh_connection(p.id)
    assert get_connection_count(p.id) == 1

    rows = build_players_presence(session, now=now)
    assert len(rows) == 1
    assert rows[0]["nickname"] == "Alice"
    assert rows[0]["is_host"] is True
    assert rows[0]["last_seen_age_s"] >= 0
