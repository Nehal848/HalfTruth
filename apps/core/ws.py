"""Shared WebSocket security helpers: strict JSON validation, bounded send queue, IP slots, shutdown."""

import asyncio
import contextlib
import json
import uuid
import weakref
from collections import deque
from typing import Any

import redis
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings

from apps.core.logging import clear_log_context, set_log_context
from apps.core.prom_metrics import ws_connection_closed, ws_connection_opened
from apps.core.ratelimit import (
    acquire_ws_ip_slot,
    client_ip_from_scope,
    refresh_ws_ip_slot,
    release_ws_ip_slot,
)
from apps.game.presence import get_redis_client

ACTIVE_WS_CONSUMERS: "weakref.WeakSet[HardenedWebSocketConsumer]" = weakref.WeakSet()


class WSFrameError(Exception):
    """Raised when an incoming WebSocket frame violates framing/size/depth constraints."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _check_json_limits(
    node: Any,
    *,
    depth: int,
    max_depth: int,
    max_keys: int,
    max_str_len: int,
) -> None:
    if isinstance(node, dict):
        if depth > max_depth:
            raise WSFrameError("bad_message", "Payload exceeds maximum nesting depth.")
        if len(node) > max_keys:
            raise WSFrameError("bad_message", "Payload object has too many keys.")
        for key, val in node.items():
            if not isinstance(key, str) or len(key) > max_str_len:
                raise WSFrameError("bad_message", "Payload key exceeds maximum length.")
            _check_json_limits(
                val,
                depth=depth + 1,
                max_depth=max_depth,
                max_keys=max_keys,
                max_str_len=max_str_len,
            )
    elif isinstance(node, list):
        if depth > max_depth:
            raise WSFrameError("bad_message", "Payload exceeds maximum nesting depth.")
        for item in node:
            _check_json_limits(
                item,
                depth=depth + 1,
                max_depth=max_depth,
                max_keys=max_keys,
                max_str_len=max_str_len,
            )
    elif isinstance(node, str):
        if len(node) > max_str_len:
            raise WSFrameError("bad_message", "Payload string exceeds maximum length.")


def parse_ws_json_frame(
    text_data: str | None,
    bytes_data: bytes | None,
    *,
    max_bytes: int | None = None,
    max_depth: int | None = None,
    max_keys: int | None = None,
    max_str_len: int | None = None,
) -> dict[str, Any]:
    """Validate and decode an inbound WebSocket text frame under strict bounds."""
    if bytes_data is not None or text_data is None:
        raise WSFrameError("bad_message", "Invalid or binary WebSocket message.")

    limit_bytes = (
        int(getattr(settings, "GAME_MAX_MESSAGE_BYTES", 8192))
        if max_bytes is None
        else int(max_bytes)
    )
    try:
        encoded = text_data.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise WSFrameError("bad_message", "Invalid UTF-8 WebSocket message.") from exc

    hard_cap = max(limit_bytes, 16384)
    if len(encoded) > hard_cap:
        raise WSFrameError("bad_message", "Message exceeds maximum byte size.")

    try:
        parsed = json.loads(text_data)
    except json.JSONDecodeError as exc:
        raise WSFrameError("bad_json", "Message must be valid JSON.") from exc

    if not isinstance(parsed, dict):
        raise WSFrameError("bad_message", "Message must be a JSON object.")

    is_webrtc = parsed.get("type") in ("webrtc_offer", "webrtc_answer", "webrtc_ice")
    if not is_webrtc and len(encoded) > limit_bytes:
        raise WSFrameError("bad_message", "Message exceeds maximum byte size.")

    limit_depth = (
        int(getattr(settings, "WS_MAX_JSON_DEPTH", 6)) if max_depth is None else int(max_depth)
    )
    limit_keys = (
        int(getattr(settings, "WS_MAX_DICT_KEYS", 32)) if max_keys is None else int(max_keys)
    )
    limit_str = (
        int(getattr(settings, "WS_MAX_STRING_LEN", 512))
        if max_str_len is None
        else int(max_str_len)
    )
    if is_webrtc and max_str_len is None:
        limit_str = max(limit_str, 16384)

    _check_json_limits(
        parsed,
        depth=1,
        max_depth=limit_depth,
        max_keys=limit_keys,
        max_str_len=limit_str,
    )
    return parsed


def _ping_redis_sync() -> bool:
    client = None
    try:
        client = get_redis_client()
        return bool(client.ping())
    except (redis.RedisError, OSError):
        return False
    finally:
        if client is not None:
            with contextlib.suppress(Exception):
                client.close()


class HardenedWebSocketConsumer(AsyncWebsocketConsumer):
    """Base async consumer providing IP slot throttling, bounded outbound queue, and 1012/4408."""

    ws_kind: str = "unknown"
    _ws_ip: str = "unknown"
    _ws_slot_id: str = ""
    _connection_id: str = ""
    _ws_metric_opened: bool = False
    _outbound_deque: deque[tuple[str, int]] | None = None
    _outbound_bytes: int = 0
    _outbound_event: asyncio.Event | None = None
    _writer_task: asyncio.Task[None] | None = None
    _slow_closing: bool = False
    _shutting_down: bool = False

    def _init_ws_hardening(self) -> None:
        self._ws_ip = client_ip_from_scope(self.scope)
        self._ws_slot_id = ""
        self._ws_metric_opened = False
        self._connection_id = uuid.uuid4().hex[:12]
        self._outbound_deque = deque()
        self._outbound_bytes = 0
        self._outbound_event = asyncio.Event()
        self._writer_task = None
        self._slow_closing = False
        self._shutting_down = False
        set_log_context(connection_id=self._connection_id)

    async def _check_redis_available(self) -> bool:
        """Verify Redis is reachable when using RedisChannelLayer; fail closed (1011) if down."""
        if self.channel_layer is None:
            return True
        if "redis" not in type(self.channel_layer).__name__.lower():
            return True
        return await database_sync_to_async(_ping_redis_sync)()

    async def _acquire_ip_slot(self) -> bool:
        allowed, slot_id = await database_sync_to_async(acquire_ws_ip_slot)(self._ws_ip)
        if not allowed:
            return False
        self._ws_slot_id = slot_id
        return True

    async def _refresh_ip_slot(self) -> None:
        if self._ws_slot_id:
            await database_sync_to_async(refresh_ws_ip_slot)(self._ws_ip, self._ws_slot_id)

    async def _release_ip_slot(self) -> None:
        slot = self._ws_slot_id
        if slot:
            self._ws_slot_id = ""
            await database_sync_to_async(release_ws_ip_slot)(self._ws_ip, slot)

    async def accept_hardened(self, subprotocol: str | None = None, headers: Any = None) -> None:
        """Accept handshake, start outbound writer task, and register socket for graceful stop."""
        await super().accept(subprotocol=subprotocol, headers=headers)
        if self._outbound_deque is None:
            self._outbound_deque = deque()
        if self._outbound_event is None:
            self._outbound_event = asyncio.Event()
        self._writer_task = asyncio.create_task(self._writer_loop())
        ACTIVE_WS_CONSUMERS.add(self)
        if not self._ws_metric_opened:
            self._ws_metric_opened = True
            ws_connection_opened(self.ws_kind)

    async def _raw_send(
        self,
        text_data: str | None = None,
        bytes_data: bytes | None = None,
        close: bool = False,
    ) -> None:
        """Direct unbuffered ASGI frame send (can be monkeypatched cleanly in backpressure tests)."""
        await super().send(text_data=text_data, bytes_data=bytes_data, close=close)

    async def _writer_loop(self) -> None:
        if self._outbound_deque is None or self._outbound_event is None:
            return
        try:
            while True:
                while self._outbound_deque:
                    frame, size_b = self._outbound_deque.popleft()
                    self._outbound_bytes = max(0, self._outbound_bytes - size_b)
                    await self._raw_send(text_data=frame)
                self._outbound_event.clear()
                if self._outbound_deque:
                    continue
                await self._outbound_event.wait()
        except asyncio.CancelledError:
            raise
        except Exception:
            # Connection closed underneath writer loop
            self._outbound_deque.clear()
            self._outbound_bytes = 0

    async def send(
        self,
        text_data: str | None = None,
        bytes_data: bytes | None = None,
        close: bool = False,
    ) -> None:
        """Queue outbound text frames under a strict size/count cap; drop slow consumers 4408."""
        if (
            self._writer_task is None
            or self._outbound_deque is None
            or self._outbound_event is None
            or text_data is None
            or close
        ):
            await self._raw_send(text_data=text_data, bytes_data=bytes_data, close=close)
            return

        if self._slow_closing:
            return

        max_msgs = int(getattr(settings, "WS_OUTBOUND_MAX_MESSAGES", 100))
        max_bytes = int(getattr(settings, "WS_OUTBOUND_MAX_BYTES", 1_048_576))
        frame_bytes = len(text_data.encode("utf-8", errors="replace"))

        if (
            len(self._outbound_deque) >= max_msgs
            or (self._outbound_bytes + frame_bytes) > max_bytes
        ):
            await self._close_slow_consumer()
            return

        self._outbound_deque.append((text_data, frame_bytes))
        self._outbound_bytes += frame_bytes
        self._outbound_event.set()

    async def _close_slow_consumer(self) -> None:
        if self._slow_closing:
            return
        self._slow_closing = True
        if self._outbound_deque is not None:
            self._outbound_deque.clear()
        self._outbound_bytes = 0
        with contextlib.suppress(Exception):
            await self._raw_send(
                text_data=json.dumps(
                    {
                        "type": "error",
                        "code": "slow_consumer",
                        "msg": "Client outbound queue exceeded; disconnecting.",
                    }
                )
            )
        with contextlib.suppress(Exception):
            await self.close(code=4408)

    async def flush_outbound(self, timeout: float = 0.5) -> None:
        """Wait briefly for queued frames (e.g., acks) to finish writing before shutdown close."""
        if not self._outbound_deque or self._writer_task is None or self._writer_task.done():
            return
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while self._outbound_deque and loop.time() < deadline:
            if self._writer_task.done():
                break
            await asyncio.sleep(0.01)

    async def graceful_shutdown(self, code: int = 1012) -> None:
        """Flush queued frames and close this consumer cleanly with `1012`."""
        if self._shutting_down:
            return
        self._shutting_down = True
        await self.flush_outbound(timeout=0.5)
        with contextlib.suppress(Exception):
            await self.close(code=code)

    async def _cleanup_ws_hardening(self, close_code: int = 1000) -> None:
        ACTIVE_WS_CONSUMERS.discard(self)
        if self._ws_metric_opened:
            self._ws_metric_opened = False
            ws_connection_closed(self.ws_kind, close_code)
        if self._writer_task is not None:
            self._writer_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._writer_task
            self._writer_task = None
        if self._outbound_deque is not None:
            self._outbound_deque.clear()
        self._outbound_bytes = 0
        await self._release_ip_slot()
        clear_log_context()


async def close_all_active_sockets(code: int = 1012) -> int:
    """Gracefully shut down every open WebSocket consumer with close code 1012."""
    consumers = list(ACTIVE_WS_CONSUMERS)
    if not consumers:
        return 0
    await asyncio.gather(
        *(c.graceful_shutdown(code=code) for c in consumers),
        return_exceptions=True,
    )
    return len(consumers)
