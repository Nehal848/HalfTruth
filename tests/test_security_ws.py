"""WebSocket security integration tests: CSWSH origin, 4429, 4408, 1012, 1011, task leaks, seq."""

import asyncio
import json
from typing import Any

import pytest
from asgiref.sync import sync_to_async
from channels.layers import channel_layers
from channels.testing import WebsocketCommunicator
from django.test import Client

from apps.core.ws import ACTIVE_WS_CONSUMERS, HardenedWebSocketConsumer, close_all_active_sockets
from apps.game.models import GameEventLog, GameSession
from apps.game.presence import reset_redis_pools
from apps.lobby.services import claim_role, set_ready, start_game
from config.asgi import application

WS_ORIGIN = (b"origin", b"http://localhost:8000")


def _setup_room(mode: str = "3P") -> tuple[GameSession, dict[str, Client]]:
    c_h, c_a, c_g = Client(), Client(), Client()
    r = c_h.post("/room/create/", {"nickname": "Host", "mode": mode, "difficulty": "normal"})
    room_code = r["Location"].strip("/").split("/")[-1]
    c_a.post("/room/join/", {"room_code": room_code, "nickname": "Anl"})
    c_g.post("/room/join/", {"room_code": room_code, "nickname": "Agt"})

    session = GameSession.objects.get(room_code=room_code)
    p_h = session.participants.get(nickname="Host")
    p_a = session.participants.get(nickname="Anl")
    p_g = session.participants.get(nickname="Agt")
    claim_role(session, p_h, "hacker")
    claim_role(session, p_a, "analyst")
    claim_role(session, p_g, "agent")
    set_ready(session, p_h, True)
    set_ready(session, p_a, True)
    set_ready(session, p_g, True)
    started = start_game(session, p_h.session_key)
    return started, {"hacker": c_h, "analyst": c_a, "agent": c_g}


async def _recv_until(
    comm: WebsocketCommunicator, pred, max_frames: int = 25
) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    for _ in range(max_frames):
        msg = json.loads(await comm.receive_from(timeout=3.0))
        frames.append(msg)
        if pred(msg):
            return frames
    raise AssertionError(f"Expected frame not observed in {frames}")


@pytest.mark.django_db(transaction=True)
async def test_ws_origin_rejection_across_endpoints(settings) -> None:
    """T2/T3: Missing, null, and cross-origin WS upgrades are denied cleanly."""
    session, clients = await sync_to_async(_setup_room)()
    settings.ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
    sk = clients["hacker"].session.session_key

    for path in (
        "/ws/echo/",
        f"/ws/lobby/{session.room_code}/",
        f"/ws/game/{session.room_code}/",
        f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
    ):
        for bad_hdrs in (
            [(b"cookie", f"sessionid={sk}".encode())],
            [(b"origin", b"null"), (b"cookie", f"sessionid={sk}".encode())],
            [(b"origin", b"https://evil.example"), (b"cookie", f"sessionid={sk}".encode())],
        ):
            comm = WebsocketCommunicator(application, path, headers=bad_hdrs)
            ok, _ = await comm.connect()
            assert not ok


@pytest.mark.django_db(transaction=True)
async def test_game_consumer_authentication_denials() -> None:
    """Game sockets reject missing sessions, unknown rooms, and nonparticipants."""
    session, clients = await sync_to_async(_setup_room)()
    session_key = clients["hacker"].session.session_key
    headers = [WS_ORIGIN, (b"cookie", f"sessionid={session_key}".encode())]

    no_session = WebsocketCommunicator(
        application,
        f"/ws/game/{session.room_code}/",
        headers=[WS_ORIGIN],
    )
    connected, close_code = await no_session.connect()
    assert not connected
    assert close_code == 4401

    missing_room = WebsocketCommunicator(
        application,
        "/ws/game/NO-SUCH-ROOM/",
        headers=headers,
    )
    connected, close_code = await missing_room.connect()
    assert not connected
    assert close_code == 4404

    stranger = Client()
    await sync_to_async(stranger.get)("/")
    stranger_headers = [
        WS_ORIGIN,
        (b"cookie", f"sessionid={stranger.cookies['sessionid'].value}".encode()),
    ]
    nonparticipant = WebsocketCommunicator(
        application,
        f"/ws/game/{session.room_code}/",
        headers=stranger_headers,
    )
    connected, close_code = await nonparticipant.connect()
    assert not connected
    assert close_code == 4403

    unclaimed = Client()
    response = await sync_to_async(unclaimed.post)(
        "/room/create/",
        {"nickname": "Unclaimed", "mode": "3P", "difficulty": "normal"},
    )
    room_code = response["Location"].strip("/").split("/")[-1]
    unclaimed_headers = [
        WS_ORIGIN,
        (b"cookie", f"sessionid={unclaimed.cookies['sessionid'].value}".encode()),
    ]
    unclaimed_socket = WebsocketCommunicator(
        application,
        f"/ws/game/{room_code}/",
        headers=unclaimed_headers,
    )
    connected, close_code = await unclaimed_socket.connect()
    assert not connected
    assert close_code == 4403


@pytest.mark.django_db(transaction=True)
async def test_ws_ip_concurrent_and_rate_limits_4429(settings) -> None:
    """T6: Exceeding WS_MAX_CONCURRENT_PER_IP or WS_NEW_PER_MIN_PER_IP closes 4429."""
    settings.WS_MAX_CONCURRENT_PER_IP = 2
    settings.WS_NEW_PER_MIN_PER_IP = 10
    session, clients = await sync_to_async(_setup_room)()
    sk = clients["hacker"].session.session_key
    hdrs = [WS_ORIGIN, (b"cookie", f"sessionid={sk}".encode())]

    c1 = WebsocketCommunicator(application, f"/ws/game/{session.room_code}/", headers=hdrs)
    c2 = WebsocketCommunicator(application, f"/ws/game/{session.room_code}/", headers=hdrs)
    c3 = WebsocketCommunicator(application, f"/ws/game/{session.room_code}/", headers=hdrs)
    try:
        assert (await c1.connect())[0]
        assert (await c2.connect())[0]
        ok3, code3 = await c3.connect()
        assert not ok3
        assert code3 == 4429
    finally:
        await c1.disconnect()
        await c2.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_ws_slow_consumer_drops_with_4408(monkeypatch, settings) -> None:
    """T6/T8: Full outbound queue emits slow_consumer error frame and closes with 4408."""
    settings.WS_OUTBOUND_MAX_MESSAGES = 5
    session, clients = await sync_to_async(_setup_room)()
    sk = clients["hacker"].session.session_key
    hdrs = [WS_ORIGIN, (b"cookie", f"sessionid={sk}".encode())]

    release_send = asyncio.Event()

    orig_raw_send = HardenedWebSocketConsumer._raw_send

    async def _stalled_raw_send(self, text_data=None, bytes_data=None, close=False):
        if text_data and '"slow_consumer"' not in text_data and not close:
            await release_send.wait()
        await orig_raw_send(self, text_data=text_data, bytes_data=bytes_data, close=close)

    monkeypatch.setattr(HardenedWebSocketConsumer, "_raw_send", _stalled_raw_send)

    comm = WebsocketCommunicator(application, f"/ws/game/{session.room_code}/", headers=hdrs)
    try:
        ok, _ = await comm.connect()
        assert ok
        deadline = asyncio.get_running_loop().time() + 2.0
        while not ACTIVE_WS_CONSUMERS and asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(0.01)
        active = list(ACTIVE_WS_CONSUMERS)
        assert active
        consumer = active[-1]

        for i in range(8):
            await consumer.send(text_data=json.dumps({"type": "pong", "t": i}))

        frames: list[dict[str, Any]] = []
        close_code = None
        for _ in range(5):
            ev = await comm.receive_output(timeout=3.0)
            if ev["type"] == "websocket.send":
                frames.append(json.loads(ev["text"]))
            elif ev["type"] == "websocket.close":
                close_code = ev["code"]
                break
        assert any(f.get("code") == "slow_consumer" for f in frames)
        assert close_code == 4408
    finally:
        release_send.set()
        await comm.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_ws_graceful_shutdown_closes_1012() -> None:
    """T8: Graceful server shutdown flushes in-flight queue and closes with 1012."""
    session, clients = await sync_to_async(_setup_room)()
    sk = clients["hacker"].session.session_key
    hdrs = [WS_ORIGIN, (b"cookie", f"sessionid={sk}".encode())]

    comm = WebsocketCommunicator(application, f"/ws/game/{session.room_code}/", headers=hdrs)
    try:
        ok, _ = await comm.connect()
        assert ok
        await _recv_until(comm, lambda m: m.get("type") == "presence")
        closed_cnt = await close_all_active_sockets(code=1012)
        assert closed_cnt >= 1
        close_msg = await comm.receive_output(timeout=3.0)
        assert close_msg["type"] == "websocket.close"
        assert close_msg["code"] == 1012
    finally:
        await comm.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_ws_200_connect_disconnect_cycles_no_task_leak(settings) -> None:
    """T6: 200 sequential WS connect/disconnect cycles leak zero background asyncio tasks."""
    settings.WS_NEW_PER_MIN_PER_IP = 500
    settings.WS_MAX_CONCURRENT_PER_IP = 500
    session, clients = await sync_to_async(_setup_room)()
    sk = clients["hacker"].session.session_key
    hdrs = [WS_ORIGIN, (b"cookie", f"sessionid={sk}".encode())]

    # Warmup once and measure baseline tasks
    warm = WebsocketCommunicator(application, f"/ws/game/{session.room_code}/", headers=hdrs)
    assert (await warm.connect())[0]
    await _recv_until(warm, lambda m: m.get("type") == "presence")
    await warm.disconnect()
    prev_count = len(asyncio.all_tasks())
    for _ in range(10):
        await asyncio.sleep(0.02)
        cur_count = len(asyncio.all_tasks())
        if cur_count >= prev_count:
            break
        prev_count = cur_count

    baseline_tasks = len(asyncio.all_tasks())
    for _ in range(200):
        comm = WebsocketCommunicator(application, f"/ws/game/{session.room_code}/", headers=hdrs)
        ok, _ = await comm.connect()
        assert ok
        await comm.disconnect()

    deadline = asyncio.get_running_loop().time() + 2.0
    while (
        len(asyncio.all_tasks()) > baseline_tasks and asyncio.get_running_loop().time() < deadline
    ):
        await asyncio.sleep(0.01)
    after_tasks = len(asyncio.all_tasks())
    assert after_tasks <= baseline_tasks


@pytest.mark.django_db(transaction=True)
async def test_ws_client_seq_idempotency_and_invalid_seq() -> None:
    """T8: Duplicate client_seq returns duplicate=True idempotently; seq<1 is rejected."""
    session, clients = await sync_to_async(_setup_room)()
    sk = clients["hacker"].session.session_key
    hdrs = [WS_ORIGIN, (b"cookie", f"sessionid={sk}".encode())]

    comm = WebsocketCommunicator(application, f"/ws/game/{session.room_code}/", headers=hdrs)
    try:
        assert (await comm.connect())[0]
        await _recv_until(comm, lambda m: m.get("type") == "presence")

        await comm.send_to(
            text_data=json.dumps(
                {
                    "type": "action",
                    "action": "terminal_cmd",
                    "payload": {"cmd": "help"},
                    "client_seq": 1,
                }
            )
        )
        ack1 = (await _recv_until(comm, lambda m: m.get("type") == "ack"))[-1]
        assert ack1["duplicate"] is False

        await comm.send_to(
            text_data=json.dumps(
                {
                    "type": "action",
                    "action": "terminal_cmd",
                    "payload": {"cmd": "help"},
                    "client_seq": 1,
                }
            )
        )
        ack2 = (await _recv_until(comm, lambda m: m.get("type") == "ack"))[-1]
        assert ack2["duplicate"] is True

        await comm.send_to(
            text_data=json.dumps(
                {
                    "type": "action",
                    "action": "terminal_cmd",
                    "payload": {"cmd": "help"},
                    "client_seq": 0,
                }
            )
        )
        err = (await _recv_until(comm, lambda m: m.get("type") == "error"))[-1]
        assert err["code"] == "invalid_payload"

        count = await sync_to_async(
            GameEventLog.objects.filter(session=session, action_type="terminal_cmd").count
        )()
        assert count == 1
    finally:
        await comm.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_ws_closes_1011_when_redis_unavailable(settings) -> None:
    """T10: When using RedisChannelLayer and Redis is down, WS connect closes cleanly with 1011."""
    settings.REDIS_URL = "redis://127.0.0.1:6399/0"
    settings.CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {"hosts": ["redis://127.0.0.1:6399/0"], "capacity": 50, "expiry": 5},
        }
    }
    reset_redis_pools()
    channel_layers._backends = {}

    session, clients = await sync_to_async(_setup_room)()
    sk = clients["hacker"].session.session_key
    hdrs = [WS_ORIGIN, (b"cookie", f"sessionid={sk}".encode())]
    comm = WebsocketCommunicator(application, f"/ws/game/{session.room_code}/", headers=hdrs)
    try:
        ok, code = await comm.connect(timeout=5.0)
        assert not ok
        assert code == 1011
    finally:
        reset_redis_pools()
        channel_layers._backends = {}


@pytest.mark.django_db(transaction=True)
async def test_ws_adversarial_fuzz_corpus_does_not_crash() -> None:
    """T6: Replay adversarial WS fuzz frames against GameConsumer cleanly without crashing."""
    import random

    from tests.fuzz_ws import _build_adversarial_frames

    session, clients = await sync_to_async(_setup_room)()
    sk = clients["hacker"].session.session_key
    hdrs = [WS_ORIGIN, (b"cookie", f"sessionid={sk}".encode())]
    comm = WebsocketCommunicator(application, f"/ws/game/{session.room_code}/", headers=hdrs)
    try:
        ok, _ = await comm.connect()
        assert ok
        await _recv_until(comm, lambda m: m.get("type") == "presence")
        frames = _build_adversarial_frames(random.Random(42))  # noqa: S311
        for frame in frames:
            if isinstance(frame, bytes):
                await comm.send_to(bytes_data=frame)
            else:
                await comm.send_to(text_data=frame)
            replies = await _recv_until(comm, lambda m: m.get("type") == "error")
            assert replies[-1]["type"] == "error"

        # Socket stays alive for valid ping after adversarial spam
        await comm.send_to(text_data=json.dumps({"type": "ping", "t": 123}))
        pongs = await _recv_until(comm, lambda m: m.get("type") == "pong")
        assert pongs[-1]["t"] == 123
    finally:
        await comm.disconnect()
