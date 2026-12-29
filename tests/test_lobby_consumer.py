"""WebSocket consumer tests for LobbyConsumer."""

import json

import pytest
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.test import Client

from apps.core.ws import HardenedWebSocketConsumer
from apps.game.models import GameSession, PlayerParticipant
from apps.lobby.services import claim_role, set_ready, start_game
from config.asgi import application

WS_HEADERS = [(b"origin", b"http://localhost:8000")]


async def _connect_with_client(client: Client, room_code: str) -> WebsocketCommunicator:
    session_cookie = client.cookies["sessionid"].value
    headers = WS_HEADERS + [(b"cookie", f"sessionid={session_cookie}".encode("ascii"))]
    communicator = WebsocketCommunicator(application, f"/ws/lobby/{room_code}/", headers=headers)
    return communicator


@pytest.mark.django_db(transaction=True)
async def test_lobby_consumer_rejects_missing_session_and_unavailable_services(monkeypatch) -> None:
    missing_session = WebsocketCommunicator(
        application,
        "/ws/lobby/ABC123/",
        headers=WS_HEADERS,
    )
    connected, close_code = await missing_session.connect()
    assert not connected
    assert close_code == 4403

    client = Client()
    response = await sync_to_async(client.post)(
        "/room/create/",
        {"nickname": "Alice", "mode": "3P", "difficulty": "normal"},
    )
    room_code = response["Location"].strip("/").split("/")[-1]
    socket = await _connect_with_client(client, room_code)

    async def redis_unavailable(self):
        return False

    monkeypatch.setattr(HardenedWebSocketConsumer, "_check_redis_available", redis_unavailable)
    connected, close_code = await socket.connect()
    assert not connected
    assert close_code == 1011

    async def redis_available(self):
        return True

    async def no_ip_slot(self):
        return False

    monkeypatch.setattr(HardenedWebSocketConsumer, "_check_redis_available", redis_available)
    monkeypatch.setattr(HardenedWebSocketConsumer, "_acquire_ip_slot", no_ip_slot)
    socket = await _connect_with_client(client, room_code)
    connected, close_code = await socket.connect()
    assert not connected
    assert close_code == 4429


@pytest.mark.django_db(transaction=True)
async def test_lobby_consumer_rejects_non_participant() -> None:
    """Non-participant is rejected on WebSocket connect."""
    c1 = Client()
    resp = await sync_to_async(c1.post)(
        "/room/create/",
        {"nickname": "Alice", "mode": "3P", "difficulty": "normal"},
    )
    room_code = resp["Location"].strip("/").split("/")[-1]

    stranger = Client()
    await sync_to_async(stranger.get)("/")
    comm = await _connect_with_client(stranger, room_code)
    connected, _ = await comm.connect()
    assert not connected


@pytest.mark.django_db(transaction=True)
async def test_lobby_consumer_live_updates_disconnect_and_start() -> None:
    """Verify live snapshot broadcasts, disconnect update, and lobby.started redirect."""
    c1, c2, c3 = Client(), Client(), Client()
    r1 = await sync_to_async(c1.post)(
        "/room/create/",
        {"nickname": "Alice", "mode": "3P", "difficulty": "normal"},
    )
    room_code = r1["Location"].strip("/").split("/")[-1]
    await sync_to_async(c2.post)("/room/join/", {"room_code": room_code, "nickname": "Bob"})
    await sync_to_async(c3.post)("/room/join/", {"room_code": room_code, "nickname": "Carol"})

    session = await sync_to_async(GameSession.objects.get)(room_code=room_code)
    participants = await sync_to_async(list)(
        PlayerParticipant.objects.filter(session=session).order_by("joined_at")
    )
    p1, p2, p3 = participants

    comm1 = await _connect_with_client(c1, room_code)
    connected1, _ = await comm1.connect()
    assert connected1

    # Initial snapshot on comm1 (via group_send)
    msg1 = await comm1.receive_json_from()
    assert msg1["type"] == "lobby.snapshot"

    await comm1.send_to(text_data="{")
    bad_frame = await comm1.receive_json_from()
    assert bad_frame["type"] == "error"
    assert bad_frame["code"] == "bad_json"

    await comm1.send_json_to({"type": "ping", "t": 17})
    ping_reply = await comm1.receive_json_from()
    assert ping_reply == {"type": "pong", "t": 17}

    # Connect comm2 -> both comm2 and comm1 receive updated snapshot
    comm2 = await _connect_with_client(c2, room_code)
    connected2, _ = await comm2.connect()
    assert connected2
    msg2 = await comm2.receive_json_from()
    assert msg2["type"] == "lobby.snapshot"
    broadcast_join = await comm1.receive_json_from()
    assert broadcast_join["type"] == "lobby.snapshot"
    assert all(p["connected"] for p in broadcast_join["snapshot"]["participants"][:2])

    # Second participant claims a role -> comm1 receives snapshot
    await sync_to_async(claim_role)(session, p2, "analyst")
    claim_msg1 = await comm1.receive_json_from()
    claim_msg2 = await comm2.receive_json_from()
    assert claim_msg1["type"] == "lobby.snapshot"
    assert claim_msg2["type"] == "lobby.snapshot"
    serialized = json.dumps(claim_msg1)
    assert session.judge_token not in serialized
    assert str(session.seed) not in serialized
    assert "world_state" not in serialized

    # Disconnect comm2 -> comm1 receives connected=False update
    await comm2.disconnect()
    disc_msg = await comm1.receive_json_from()
    assert disc_msg["type"] == "lobby.snapshot"
    p2_entry = next(p for p in disc_msg["snapshot"]["participants"] if p["id"] == p2.id)
    assert p2_entry["connected"] is False

    # Claim remaining roles & ready all, then start_game -> comm1 receives lobby.started
    await sync_to_async(claim_role)(session, p1, "hacker")
    await comm1.receive_json_from()
    await sync_to_async(claim_role)(session, p3, "agent")
    await comm1.receive_json_from()
    await sync_to_async(set_ready)(session, p1, True)
    await comm1.receive_json_from()
    await sync_to_async(set_ready)(session, p2, True)
    await comm1.receive_json_from()
    await sync_to_async(set_ready)(session, p3, True)
    await comm1.receive_json_from()

    await sync_to_async(start_game)(session, session.host_session_key)
    started_msg = await comm1.receive_json_from()
    assert started_msg == {"type": "lobby.started", "play_url": f"/play/{room_code}/"}

    await get_channel_layer().group_send(
        f"lobby_{session.id}",
        {"type": "lobby.closed", "reason": "host_ended"},
    )
    close_event = await comm1.receive_output()
    assert close_event == {"type": "websocket.close", "code": 4409}

    await comm1.disconnect()
