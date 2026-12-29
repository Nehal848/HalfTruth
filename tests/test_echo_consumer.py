"""Tests for EchoConsumer WebSocket behavior."""

import pytest
from channels.testing import WebsocketCommunicator

from config.asgi import application

pytestmark = pytest.mark.django_db

WS_HEADERS = [(b"origin", b"http://localhost:8000")]


async def test_echo_consumer_connects() -> None:
    """Client can connect to /ws/echo/."""
    communicator = WebsocketCommunicator(application, "/ws/echo/", headers=WS_HEADERS)
    connected, _ = await communicator.connect()
    assert connected
    await communicator.disconnect()


async def test_echo_consumer_echoes_valid_json() -> None:
    """Valid JSON payload is echoed back wrapped in an echo envelope."""
    communicator = WebsocketCommunicator(application, "/ws/echo/", headers=WS_HEADERS)
    connected, _ = await communicator.connect()
    assert connected

    payload = {"message": "hello halftruth"}
    await communicator.send_json_to(payload)
    response = await communicator.receive_json_from()
    assert response == {"type": "echo", "data": payload}

    await communicator.disconnect()


async def test_echo_consumer_rejects_invalid_json() -> None:
    """Invalid JSON payload returns a bad_json error."""
    communicator = WebsocketCommunicator(application, "/ws/echo/", headers=WS_HEADERS)
    connected, _ = await communicator.connect()
    assert connected

    await communicator.send_to(text_data="not-valid-json{")
    response = await communicator.receive_json_from()
    assert response == {"type": "error", "code": "bad_json"}

    await communicator.disconnect()


async def test_echo_consumer_broadcasts_across_connections() -> None:
    """Broadcast message is delivered to all connected clients in the group."""
    comm1 = WebsocketCommunicator(application, "/ws/echo/", headers=WS_HEADERS)
    comm2 = WebsocketCommunicator(application, "/ws/echo/", headers=WS_HEADERS)

    connected1, _ = await comm1.connect()
    connected2, _ = await comm2.connect()
    assert connected1 and connected2

    await comm1.send_json_to({"type": "broadcast", "data": "signal-test"})

    resp1 = await comm1.receive_json_from()
    resp2 = await comm2.receive_json_from()

    assert resp1 == {"type": "broadcast", "data": "signal-test"}
    assert resp2 == {"type": "broadcast", "data": "signal-test"}

    await comm1.disconnect()
    await comm2.disconnect()
