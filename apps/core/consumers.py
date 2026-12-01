"""WebSocket consumers for the core app."""

import json
from typing import Any

from channels.generic.websocket import AsyncWebsocketConsumer


class EchoConsumer(AsyncWebsocketConsumer):
    """Echo and broadcast WebSocket consumer for verifying Channels + Redis."""

    GROUP_NAME = "echo_test"

    async def connect(self) -> None:
        if self.channel_layer is not None:
            await self.channel_layer.group_add(self.GROUP_NAME, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code: int) -> None:
        if self.channel_layer is not None:
            await self.channel_layer.group_discard(self.GROUP_NAME, self.channel_name)

    async def receive(self, text_data: str | None = None, bytes_data: bytes | None = None) -> None:
        if text_data is None:
            await self.send(text_data=json.dumps({"type": "error", "code": "bad_json"}))
            return

        try:
            payload: Any = json.loads(text_data)
        except json.JSONDecodeError:
            await self.send(text_data=json.dumps({"type": "error", "code": "bad_json"}))
            return

        if isinstance(payload, dict) and payload.get("type") == "broadcast":
            if self.channel_layer is not None:
                await self.channel_layer.group_send(
                    self.GROUP_NAME,
                    {
                        "type": "echo.broadcast",
                        "data": payload.get("data"),
                    },
                )
            return

        await self.send(text_data=json.dumps({"type": "echo", "data": payload}))

    async def echo_broadcast(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {
                    "type": "broadcast",
                    "data": event.get("data"),
                }
            )
        )
