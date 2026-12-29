"""Read-only WebSocket consumer for Judge / Spectator dashboards."""

import asyncio
import contextlib
import json
import logging
import secrets
import time
from collections import deque
from typing import Any
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from django.conf import settings
from django.utils import timezone

from apps.core.logging import set_log_context
from apps.core.ws import HardenedWebSocketConsumer, WSFrameError, parse_ws_json_frame
from apps.game.broadcast import build_judge_payload, judge_group_name
from apps.game.events import serialize_judge_event
from apps.game.metrics import (
    collect_metrics_snapshot,
    decrement_spectator,
    increment_spectator,
    refresh_spectator,
)
from apps.game.models import GameEventLog, GameSession
from apps.game.services import remaining_ms
from apps.lobby.services import lobby_group_name, lobby_snapshot
from apps.spectate.security import (
    is_judge_throttled,
    record_judge_failure,
)

logger = logging.getLogger("apps.spectate.consumers")

MAX_READ_ONLY_VIOLATIONS = 5
SLOT_REFRESH_THROTTLE_SECONDS = 30.0


class SpectatorConsumer(HardenedWebSocketConsumer):
    """Strictly read-only judge WebSocket consumer; never mutates game/player state."""

    ws_kind = "spectate"
    session_id: Any = None
    room_code: str = ""
    judge_group: str | None = None
    lobby_group: str | None = None
    waiting_lobby: bool = False
    _counted: bool = False
    _violations: int = 0
    _last_slot_refresh_monotonic: float = 0.0
    _msg_timestamps: deque[float]
    _metrics_task: asyncio.Task[None] | None = None

    async def connect(self) -> None:
        self._init_ws_hardening()
        self._msg_timestamps = deque()
        self._violations = 0
        self._counted = False
        self._metrics_task = None
        self._last_slot_refresh_monotonic = time.monotonic()

        raw_code = self.scope["url_route"]["kwargs"].get("room_code", "")
        self.room_code = raw_code.strip().upper()
        qs = parse_qs(self.scope.get("query_string", b"").decode("utf-8", errors="ignore"))
        token = (qs.get("token") or [""])[0]
        ip = self._ws_ip

        if not await self._check_redis_available():
            await self.close(code=1011)
            return

        if await database_sync_to_async(is_judge_throttled)(ip):
            await self.close(code=4429)
            return

        if not self.room_code:
            await self.close(code=4404)
            return

        if not await self._acquire_ip_slot():
            await self.close(code=4429)
            return

        code, auth = await self._authenticate(self.room_code, token, ip)
        if auth is None:
            await self._release_ip_slot()
            await self.close(code=code)
            return

        self.session_id, is_waiting, initial_messages = auth
        self._counted = True
        self.judge_group = judge_group_name(self.session_id)
        self.waiting_lobby = is_waiting
        set_log_context(session_id=self.session_id, role="judge")

        if self.channel_layer is not None:
            try:
                await self.channel_layer.group_add(self.judge_group, self.channel_name)
                if is_waiting:
                    self.lobby_group = lobby_group_name(self.session_id)
                    await self.channel_layer.group_add(self.lobby_group, self.channel_name)
            except Exception as exc:
                logger.warning(
                    "spectator_connect_channel_error session_id=%s error=%s", self.session_id, exc
                )
                if self._counted and self.session_id is not None:
                    await database_sync_to_async(decrement_spectator)(self.session_id)
                    self._counted = False
                await self._release_ip_slot()
                await self.close(code=1011)
                return

        await self.accept_hardened()
        for msg in initial_messages:
            await self.send(text_data=json.dumps(msg))

        interval = float(getattr(settings, "JUDGE_METRICS_INTERVAL_SECONDS", 2.0))
        self._metrics_task = asyncio.create_task(self._metrics_loop(interval))

    async def disconnect(self, close_code: int) -> None:
        try:
            if self._metrics_task is not None:
                self._metrics_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._metrics_task
                self._metrics_task = None

            if self._counted and self.session_id is not None:
                await database_sync_to_async(decrement_spectator)(self.session_id)
                self._counted = False

            if self.channel_layer is not None:
                if self.judge_group is not None:
                    with contextlib.suppress(Exception):
                        await self.channel_layer.group_discard(self.judge_group, self.channel_name)
                if self.lobby_group is not None:
                    with contextlib.suppress(Exception):
                        await self.channel_layer.group_discard(self.lobby_group, self.channel_name)
        finally:
            await self._cleanup_ws_hardening(close_code)

    async def receive(
        self,
        text_data: str | None = None,
        bytes_data: bytes | None = None,
    ) -> None:
        now = time.monotonic()
        rate_limit = int(getattr(settings, "JUDGE_MSG_RATE_PER_SEC", 5))
        while self._msg_timestamps and now - self._msg_timestamps[0] > 1.0:
            self._msg_timestamps.popleft()
        if len(self._msg_timestamps) >= rate_limit:
            await self.send(
                text_data=json.dumps(
                    {"type": "error", "code": "rate_limited", "msg": "Too many messages per second"}
                )
            )
            return
        self._msg_timestamps.append(now)

        try:
            data = parse_ws_json_frame(text_data, bytes_data)
        except WSFrameError:
            await self._record_violation()
            return

        msg_type = data.get("type")
        if msg_type == "ping":
            if self.session_id is not None:
                await database_sync_to_async(refresh_spectator)(self.session_id)
            if (now - self._last_slot_refresh_monotonic) >= SLOT_REFRESH_THROTTLE_SECONDS:
                self._last_slot_refresh_monotonic = now
                await self._refresh_ip_slot()
            await self.send(
                text_data=json.dumps(
                    {
                        "type": "pong",
                        "t": data.get("t"),
                        "server_t": int(timezone.now().timestamp() * 1000),
                    }
                )
            )
            return

        if msg_type == "sync":
            messages = await self._build_sync_messages()
            for msg in messages:
                await self.send(text_data=json.dumps(msg))
            return

        await self._record_violation()

    async def _record_violation(self) -> None:
        self._violations += 1
        await self.send(
            text_data=json.dumps(
                {"type": "error", "code": "read_only", "msg": "Spectators cannot act"}
            )
        )
        if self._violations >= MAX_READ_ONLY_VIOLATIONS:
            await self.flush_outbound(timeout=0.5)
            await self.close(code=4403)

    async def _metrics_loop(self, interval: float) -> None:
        try:
            while True:
                payload = await self._collect_metrics()
                if payload is not None:
                    await self.send(text_data=json.dumps(payload))
                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            raise

    # --- Group Handlers ---

    async def judge_state(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {
                    "type": "judge_state",
                    "version": event["version"],
                    "views": event["views"],
                    "full": event["full"],
                    "answer_key": event["answer_key"],
                    "status": event["status"],
                }
            )
        )

    async def judge_event(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {
                    "type": "judge_event",
                    "event": event["event"],
                }
            )
        )

    async def presence_update(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {
                    "type": "presence",
                    "players": event["players"],
                }
            )
        )

    async def game_clock(self, event: dict[str, Any]) -> None:
        msg: dict[str, Any] = {
            "type": "clock",
            "remaining_ms": event["remaining_ms"],
        }
        if "server_t" in event:
            msg["server_t"] = event["server_t"]
        await self.send(text_data=json.dumps(msg))

    async def game_end(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {
                    "type": "end",
                    "result": event["result"],
                    "reason": event.get("reason"),
                    "version": event.get("version"),
                }
            )
        )

    async def judge_revoke(self, event: dict[str, Any]) -> None:
        await self.send(text_data=json.dumps({"type": "revoked"}))
        await self.flush_outbound(timeout=0.5)
        await self.close(code=4410)

    async def lobby_snapshot(self, event: dict[str, Any]) -> None:
        if self.waiting_lobby:
            await self.send(text_data=json.dumps({"type": "lobby", "snapshot": event["snapshot"]}))

    async def lobby_started(self, event: dict[str, Any]) -> None:
        await self._transition_from_lobby()

    async def judge_started(self, event: dict[str, Any]) -> None:
        await self._transition_from_lobby()

    async def _transition_from_lobby(self) -> None:
        if not self.waiting_lobby:
            return
        self.waiting_lobby = False
        if self.channel_layer is not None and self.lobby_group is not None:
            with contextlib.suppress(Exception):
                await self.channel_layer.group_discard(self.lobby_group, self.channel_name)
            self.lobby_group = None
        messages = await self._build_sync_messages()
        for msg in messages:
            await self.send(text_data=json.dumps(msg))

    # --- DB Helpers ---

    @staticmethod
    def _build_initial_messages(game_session: GameSession) -> tuple[bool, list[dict[str, Any]]]:
        now = timezone.now()
        if game_session.status == GameSession.Status.WAITING:
            return True, [{"type": "lobby", "snapshot": lobby_snapshot(game_session)}]

        payload = build_judge_payload(game_session, now=now)
        backlog = int(getattr(settings, "JUDGE_EVENT_BACKLOG", 200))
        events_qs = GameEventLog.objects.filter(session=game_session).order_by("-seq")[:backlog]
        events = [serialize_judge_event(ev, game_session.started_at) for ev in reversed(events_qs)]

        snapshot_msg: dict[str, Any] = {
            "type": "judge_snapshot",
            "version": payload["version"],
            "session": payload["session"],
            "views": payload["views"],
            "full": payload["full"],
            "answer_key": payload["answer_key"],
            "players": payload["players"],
            "events": events,
            "timing": payload["timing"],
        }
        rem_ms = (
            0
            if game_session.status in (GameSession.Status.WON, GameSession.Status.LOST)
            else remaining_ms(game_session, now=now)
        )
        clock_msg: dict[str, Any] = {
            "type": "clock",
            "remaining_ms": rem_ms,
            "server_t": int(now.timestamp() * 1000),
        }
        messages: list[dict[str, Any]] = [snapshot_msg, clock_msg]

        if game_session.status in (GameSession.Status.WON, GameSession.Status.LOST):
            end_event = (
                game_session.events.filter(action_type="game_ended").order_by("-seq").first()
            )
            reason = (
                (end_event.result.get("reason") or end_event.payload.get("reason"))
                if end_event is not None
                else None
            )
            messages.append(
                {
                    "type": "end",
                    "result": game_session.status,
                    "reason": reason,
                    "version": game_session.version,
                }
            )
        return False, messages

    @database_sync_to_async
    def _authenticate(
        self,
        room_code: str,
        token: str,
        ip: str,
    ) -> tuple[int, tuple[Any, bool, list[dict[str, Any]]] | None]:
        try:
            game_session = GameSession.objects.get(room_code=room_code)
        except GameSession.DoesNotExist:
            record_judge_failure(ip)
            return 4404, None

        if not token or not secrets.compare_digest(token, game_session.judge_token):
            record_judge_failure(ip)
            code = 4429 if is_judge_throttled(ip) else 4401
            return code, None

        max_spec = int(getattr(settings, "JUDGE_MAX_SPECTATORS", 20))
        count = increment_spectator(game_session.id)
        if count > max_spec:
            decrement_spectator(game_session.id)
            return 4429, None

        is_waiting, messages = self._build_initial_messages(game_session)
        return 0, (game_session.id, is_waiting, messages)

    @database_sync_to_async
    def _build_sync_messages(self) -> list[dict[str, Any]]:
        if self.session_id is None:
            return []
        try:
            game_session = GameSession.objects.get(pk=self.session_id)
        except GameSession.DoesNotExist:
            return []
        is_waiting, messages = self._build_initial_messages(game_session)
        self.waiting_lobby = is_waiting
        return messages

    @database_sync_to_async
    def _collect_metrics(self) -> dict[str, Any] | None:
        if self.session_id is None:
            return None
        try:
            game_session = GameSession.objects.get(pk=self.session_id)
        except GameSession.DoesNotExist:
            return None
        return collect_metrics_snapshot(game_session)
