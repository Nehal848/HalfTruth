"""WebSocket consumers for the core app."""

import contextlib
import json
import logging
from typing import Any

from apps.core.ws import HardenedWebSocketConsumer, WSFrameError, parse_ws_json_frame

logger = logging.getLogger("apps.core.consumers")


class EchoConsumer(HardenedWebSocketConsumer):
    """Echo and broadcast WebSocket consumer for verifying Channels + Redis."""

    ws_kind = "echo"
    GROUP_NAME = "echo_test"

    async def connect(self) -> None:
        self._init_ws_hardening()
        if not await self._check_redis_available():
            await self.close(code=1011)
            return
        if not await self._acquire_ip_slot():
            await self.close(code=4429)
            return

        if self.channel_layer is not None:
            try:
                await self.channel_layer.group_add(self.GROUP_NAME, self.channel_name)
            except Exception as exc:
                logger.warning("echo_connect_channel_error error=%s", exc)
                await self._release_ip_slot()
                await self.close(code=1011)
                return

        await self.accept_hardened()

    async def disconnect(self, close_code: int) -> None:
        try:
            if self.channel_layer is not None:
                with contextlib.suppress(Exception):
                    await self.channel_layer.group_discard(self.GROUP_NAME, self.channel_name)
        finally:
            await self._cleanup_ws_hardening(close_code)

    async def receive(
        self,
        text_data: str | None = None,
        bytes_data: bytes | None = None,
    ) -> None:
        try:
            payload = parse_ws_json_frame(text_data, bytes_data)
        except WSFrameError as exc:
            await self.send(text_data=json.dumps({"type": "error", "code": exc.code}))
            return

        if payload.get("type") == "broadcast":
            if self.channel_layer is not None:
                with contextlib.suppress(Exception):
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
