"""WebSocket consumer for authenticated real-time game sessions."""

import contextlib
import json
import logging
import time
from collections import deque
from typing import Any

from channels.db import database_sync_to_async
from django.conf import settings
from django.utils import timezone

from apps.core.logging import set_log_context
from apps.core.ws import HardenedWebSocketConsumer, WSFrameError, parse_ws_json_frame
from apps.game import projector
from apps.game.broadcast import judge_group_name
from apps.game.metrics import record_latency
from apps.game.models import GameSession, PlayerParticipant
from apps.game.pipeline import ActionError, ActionResult, process_action
from apps.game.presence import (
    build_players_presence,
    decrement_connection,
    increment_connection,
    refresh_connection,
)
from apps.game.services import game_group_name, remaining_ms, role_group_name, settle_if_expired

logger = logging.getLogger("apps.game.consumers")

MAX_ACTIONS_PER_SECOND = 20
MAX_ICE_PER_SECOND = 60
VALID_VOICE_ROLES = ("hacker", "analyst", "agent", "coordinator")
VALID_VOICE_STATES = ("offline", "connected", "muted", "speaking")
PING_LAST_SEEN_THROTTLE_SECONDS = 10.0
SLOT_REFRESH_THROTTLE_SECONDS = 30.0


class GameConsumer(HardenedWebSocketConsumer):
    """Per-role authenticated WebSocket consumer routed through process_action."""

    ws_kind = "game"
    session_id: Any = None
    participant_id: int | None = None
    role: str | None = None
    team_group: str | None = None
    role_group: str | None = None
    _action_timestamps: deque[float]
    _ice_timestamps: deque[float]
    _last_seen_db_monotonic: float = 0.0
    _last_slot_refresh_monotonic: float = 0.0
    _last_set_power_monotonic: float = 0.0

    async def connect(self) -> None:
        self._init_ws_hardening()
        self._action_timestamps = deque()
        self._ice_timestamps = deque()
        self._last_seen_db_monotonic = 0.0
        self._last_slot_refresh_monotonic = 0.0
        self._last_set_power_monotonic = 0.0

        raw_code = self.scope["url_route"]["kwargs"].get("room_code", "")
        room_code = raw_code.strip().upper()
        session = self.scope.get("session")
        session_key = getattr(session, "session_key", None)

        if not session_key:
            await self.close(code=4401)
            return
        if not room_code:
            await self.close(code=4404)
            return

        if not await self._check_redis_available():
            await self.close(code=1011)
            return

        if not await self._acquire_ip_slot():
            await self.close(code=4429)
            return

        status_code, auth = await self._authenticate(room_code, session_key)
        if auth is None:
            await self._release_ip_slot()
            await self.close(code=status_code)
            return

        self.session_id, self.participant_id, self.role, snapshot, clock_msg, players = auth
        now_mono = time.monotonic()
        self._last_seen_db_monotonic = now_mono
        self._last_slot_refresh_monotonic = now_mono
        self.team_group = game_group_name(self.session_id)
        self.role_group = role_group_name(self.session_id, self.role)
        set_log_context(
            session_id=self.session_id,
            participant_id=self.participant_id,
            role=self.role,
        )

        if self.channel_layer is not None:
            try:
                await self.channel_layer.group_add(self.team_group, self.channel_name)
                await self.channel_layer.group_add(self.role_group, self.channel_name)
            except Exception as exc:
                logger.warning(
                    "game_connect_channel_error session_id=%s error=%s", self.session_id, exc
                )
                if self.participant_id is not None and self.session_id is not None:
                    await self._mark_disconnected(self.session_id, self.participant_id)
                await self._release_ip_slot()
                await self.close(code=1011)
                return

        await self.accept_hardened()
        await self.send(
            text_data=json.dumps(
                {
                    "type": "state",
                    "version": snapshot["version"],
                    "state": snapshot,
                }
            )
        )
        if clock_msg is not None:
            await self.send(text_data=json.dumps(clock_msg))
        await self.send(text_data=json.dumps({"type": "presence", "players": players}))

        if self.channel_layer is not None:
            with contextlib.suppress(Exception):
                await self.channel_layer.group_send(
                    self.team_group,
                    {"type": "game.presence", "players": players},
                )
                await self.channel_layer.group_send(
                    judge_group_name(self.session_id),
                    {"type": "presence.update", "players": players},
                )

    async def disconnect(self, close_code: int) -> None:
        try:
            players: list[dict[str, Any]] | None = None
            if self.participant_id is not None and self.session_id is not None:
                players = await self._mark_disconnected(self.session_id, self.participant_id)
            if self.channel_layer is not None:
                if self.team_group is not None:
                    with contextlib.suppress(Exception):
                        await self.channel_layer.group_discard(self.team_group, self.channel_name)
                        if players is not None:
                            await self.channel_layer.group_send(
                                self.team_group,
                                {"type": "game.presence", "players": players},
                            )
                            await self.channel_layer.group_send(
                                judge_group_name(self.session_id),
                                {"type": "presence.update", "players": players},
                            )
                if self.role_group is not None:
                    with contextlib.suppress(Exception):
                        await self.channel_layer.group_discard(self.role_group, self.channel_name)
        finally:
            await self._cleanup_ws_hardening(close_code)

    async def receive(
        self,
        text_data: str | None = None,
        bytes_data: bytes | None = None,
    ) -> None:
        try:
            data = parse_ws_json_frame(text_data, bytes_data)
        except WSFrameError as exc:
            await self._send_error(exc.code, exc.message)
            return

        msg_type = data.get("type")
        if msg_type == "ping":
            await self._handle_ping()
            await self.send(text_data=json.dumps({"type": "pong", "t": data.get("t")}))
            return

        if msg_type == "sync":
            synced = await self._get_sync_snapshot()
            if synced is not None:
                snapshot, clock_msg, players = synced
                await self.send(
                    text_data=json.dumps(
                        {
                            "type": "state",
                            "version": snapshot["version"],
                            "state": snapshot,
                        }
                    )
                )
                if clock_msg is not None:
                    await self.send(text_data=json.dumps(clock_msg))
                await self.send(text_data=json.dumps({"type": "presence", "players": players}))
            return

        if msg_type in ("webrtc_offer", "webrtc_answer", "webrtc_ice", "voice_state"):
            await self._handle_voice_signal(msg_type, data)
            return

        if msg_type != "action":
            await self._send_error("unknown_type", f"Unsupported message type '{msg_type}'.")
            return

        client_seq = data.get("client_seq")
        if client_seq is not None and (
            isinstance(client_seq, bool) or not isinstance(client_seq, int) or client_seq < 1
        ):
            await self._send_error("invalid_payload", "'client_seq' must be a positive integer.")
            return

        now = time.monotonic()
        while self._action_timestamps and now - self._action_timestamps[0] > 1.0:
            self._action_timestamps.popleft()
        if len(self._action_timestamps) >= MAX_ACTIONS_PER_SECOND:
            await self._send_error(
                "rate_limited",
                "Too many actions per second.",
                client_seq=client_seq,
            )
            return
        self._action_timestamps.append(now)

        action = data.get("action")
        payload = data.get("payload", {})
        if not isinstance(action, str) or not isinstance(payload, dict):
            await self._send_error(
                "invalid_payload",
                "Action and payload object are required.",
                client_seq=client_seq,
            )
            return

        if action == "set_power":
            min_interval_s = (
                float(getattr(settings, "ENV_COORDINATOR_ACTION_MIN_INTERVAL_MS", 400)) / 1000.0
            )
            if (
                self._last_set_power_monotonic > 0.0
                and (now - self._last_set_power_monotonic) < min_interval_s
            ):
                await self._send_error(
                    "rate_limited",
                    "Power routing adjustments are throttled.",
                    client_seq=client_seq,
                )
                return
            self._last_set_power_monotonic = now

        action_t0 = time.perf_counter()
        try:
            result = await self._run_action(action, payload, client_seq)
        except ActionError as exc:
            await self._send_error(
                exc.code,
                exc.message,
                client_seq=client_seq,
                feedback=exc.feedback,
            )
            return

        ack_msg: dict[str, Any] = {
            "type": "ack",
            "action": action,
            "version": result.version,
            "feedback": result.feedback,
            "duplicate": result.duplicate,
        }
        if client_seq is not None:
            ack_msg["client_seq"] = client_seq
        await self.send(text_data=json.dumps(ack_msg))
        ack_elapsed_ms = (time.perf_counter() - action_t0) * 1000.0
        await self._record_ack_latency(self.session_id, ack_elapsed_ms)

    async def _handle_ping(self) -> None:
        if self.participant_id is None:
            return
        now_mono = time.monotonic()
        should_touch_db = (
            now_mono - self._last_seen_db_monotonic
        ) >= PING_LAST_SEEN_THROTTLE_SECONDS
        if should_touch_db:
            self._last_seen_db_monotonic = now_mono
        if (now_mono - self._last_slot_refresh_monotonic) >= SLOT_REFRESH_THROTTLE_SECONDS:
            self._last_slot_refresh_monotonic = now_mono
            await self._refresh_ip_slot()
        await self._refresh_ping_presence(self.participant_id, should_touch_db)

    async def game_state(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {
                    "type": "state",
                    "version": event["version"],
                    "state": event["state"],
                }
            )
        )

    async def game_event(self, event: dict[str, Any]) -> None:
        await self.send(text_data=json.dumps(event["event"]))

    async def game_clock(self, event: dict[str, Any]) -> None:
        msg: dict[str, Any] = {
            "type": "clock",
            "remaining_ms": event["remaining_ms"],
        }
        if "server_t" in event:
            msg["server_t"] = event["server_t"]
        await self.send(text_data=json.dumps(msg))

    async def game_presence(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {
                    "type": "presence",
                    "players": event["players"],
                }
            )
        )

    async def game_end(self, event: dict[str, Any]) -> None:
        msg: dict[str, Any] = {
            "type": "end",
            "result": event["result"],
            "summary": event.get("summary", {}),
        }
        if "reason" in event and event["reason"] is not None:
            msg["reason"] = event["reason"]
        await self.send(text_data=json.dumps(msg))

    async def _send_error(
        self,
        code: str,
        msg: str,
        *,
        client_seq: int | None = None,
        feedback: dict[str, Any] | None = None,
    ) -> None:
        err: dict[str, Any] = {"type": "error", "code": code, "msg": msg}
        if client_seq is not None:
            err["client_seq"] = client_seq
        if feedback:
            err["feedback"] = feedback
        await self.send(text_data=json.dumps(err))

    @database_sync_to_async
    def _run_action(
        self,
        action: str,
        payload: dict[str, Any],
        client_seq: int | None,
    ) -> ActionResult:
        if self.participant_id is None:
            raise ActionError("not_participant", "Participant not authenticated.")
        return process_action(
            self.session_id,
            self.participant_id,
            action,
            payload,
            client_seq=client_seq,
        )

    @database_sync_to_async
    def _record_ack_latency(self, session_id: Any, ms: float) -> None:
        record_latency(session_id, "ack_ms", ms)

    @database_sync_to_async
    def _refresh_ping_presence(self, participant_id: int, touch_db: bool) -> None:
        refresh_connection(participant_id)
        if touch_db:
            PlayerParticipant.objects.filter(pk=participant_id).update(
                last_seen=timezone.now(),
                connected=True,
            )
            if self.session_id is not None:
                expired = GameSession.objects.filter(
                    pk=self.session_id,
                    status=GameSession.Status.ACTIVE,
                    expires_at__lte=timezone.now(),
                ).first()
                if expired is not None:
                    settle_if_expired(expired)

    @staticmethod
    def _build_snapshot_bundle(
        game_session: GameSession,
        role: str,
    ) -> tuple[dict[str, Any], dict[str, Any] | None, list[dict[str, Any]]]:
        now = timezone.now()
        duration_ms = projector.compute_duration_ms(
            game_session.mode,
            game_session.difficulty,
            game_session.started_at,
            game_session.expires_at,
        )
        snapshot = projector.project(
            game_session.world_state,
            role,
            version=game_session.version,
            status=game_session.status,
            duration_ms=duration_ms,
            started_at=game_session.started_at,
            now=now,
        )
        clock_msg: dict[str, Any] | None = None
        if game_session.expires_at is not None:
            clock_msg = {
                "type": "clock",
                "remaining_ms": remaining_ms(game_session, now=now),
                "server_t": int(now.timestamp() * 1000),
            }
        players = build_players_presence(game_session, now=now)
        return snapshot, clock_msg, players

    @database_sync_to_async
    def _authenticate(
        self,
        room_code: str,
        session_key: str,
    ) -> tuple[
        int,
        tuple[Any, int, str, dict[str, Any], dict[str, Any] | None, list[dict[str, Any]]] | None,
    ]:
        try:
            game_session = GameSession.objects.get(room_code=room_code)
        except GameSession.DoesNotExist:
            return 4404, None

        try:
            participant = PlayerParticipant.objects.get(
                session=game_session,
                session_key=session_key,
            )
        except PlayerParticipant.DoesNotExist:
            return 4403, None

        if not participant.role:
            return 4403, None

        game_session = settle_if_expired(game_session)
        increment_connection(participant.id)
        participant.connected = True
        participant.save(update_fields=["connected", "last_seen"])

        snapshot, clock_msg, players = self._build_snapshot_bundle(
            game_session,
            participant.role,
        )
        return 0, (
            game_session.id,
            participant.id,
            participant.role,
            snapshot,
            clock_msg,
            players,
        )

    @database_sync_to_async
    def _get_sync_snapshot(
        self,
    ) -> tuple[dict[str, Any], dict[str, Any] | None, list[dict[str, Any]]] | None:
        if self.session_id is None or self.role is None:
            return None
        try:
            game_session = GameSession.objects.get(pk=self.session_id)
        except GameSession.DoesNotExist:
            return None
        game_session = settle_if_expired(game_session)
        return self._build_snapshot_bundle(game_session, self.role)

    @database_sync_to_async
    def _mark_disconnected(
        self,
        session_id: Any,
        participant_id: int,
    ) -> list[dict[str, Any]] | None:
        remaining = decrement_connection(participant_id)
        now = timezone.now()
        if remaining <= 0:
            PlayerParticipant.objects.filter(
                pk=participant_id,
                session_id=session_id,
            ).update(connected=False, last_seen=now)
        try:
            game_session = GameSession.objects.get(pk=session_id)
        except GameSession.DoesNotExist:
            return None
        return build_players_presence(game_session, now=now)

    async def _handle_voice_signal(self, msg_type: str, data: dict[str, Any]) -> None:
        """Relay ephemeral WebRTC signaling and voice status without touching PostgreSQL."""
        if self.channel_layer is None or self.session_id is None or self.role is None:
            return

        if msg_type == "voice_state":
            state = data.get("state")
            if state not in VALID_VOICE_STATES:
                await self._send_error("invalid_payload", "Invalid voice_state value.")
                return
            if self.team_group is not None:
                await self.channel_layer.group_send(
                    self.team_group,
                    {
                        "type": "voice_state_event",
                        "payload": {
                            "type": "voice_state",
                            "role": self.role,
                            "state": state,
                        },
                    },
                )
            return

        if msg_type == "webrtc_ice":
            now = time.monotonic()
            while self._ice_timestamps and now - self._ice_timestamps[0] > 1.0:
                self._ice_timestamps.popleft()
            if len(self._ice_timestamps) >= MAX_ICE_PER_SECOND:
                await self._send_error("rate_limited", "Too many ICE candidates per second.")
                return
            self._ice_timestamps.append(now)

        target_role = data.get("target_role")
        if target_role not in VALID_VOICE_ROLES or target_role == self.role:
            await self._send_error("invalid_payload", "Invalid target_role for WebRTC signal.")
            return

        relay_payload: dict[str, Any] = {
            "type": msg_type,
            "sender_role": self.role,
            "target_role": target_role,
        }
        if msg_type in ("webrtc_offer", "webrtc_answer"):
            relay_payload["sdp"] = data.get("sdp")
        elif msg_type == "webrtc_ice":
            relay_payload["candidate"] = data.get("candidate")

        await self.channel_layer.group_send(
            role_group_name(self.session_id, target_role),
            {
                "type": "webrtc_signal",
                "payload": relay_payload,
            },
        )

    async def webrtc_signal(self, event: dict[str, Any]) -> None:
        """Forward targeted WebRTC offer/answer/ICE signal to this seat."""
        await self.send(text_data=json.dumps(event["payload"]))

    async def voice_state_event(self, event: dict[str, Any]) -> None:
        """Broadcast peer voice status update to this seat."""
        await self.send(text_data=json.dumps(event["payload"]))
