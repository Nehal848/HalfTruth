"""WebSocket consumer for live lobby updates."""

import contextlib
import json
import logging
from typing import Any

from channels.db import database_sync_to_async

from apps.core.logging import set_log_context
from apps.core.ws import HardenedWebSocketConsumer, WSFrameError, parse_ws_json_frame
from apps.game.models import GameSession, PlayerParticipant
from apps.lobby.services import lobby_group_name, lobby_snapshot

logger = logging.getLogger("apps.lobby.consumers")


class LobbyConsumer(HardenedWebSocketConsumer):
    """Broadcasts lobby snapshots and game-start redirects to room participants."""

    ws_kind = "lobby"
    session_id: Any = None
    participant_id: int | None = None
    group_name: str | None = None

    async def connect(self) -> None:
        self._init_ws_hardening()
        raw_code = self.scope["url_route"]["kwargs"].get("room_code", "")
        room_code = raw_code.strip().upper()
        session = self.scope.get("session")
        session_key = getattr(session, "session_key", None)

        if not session_key or not room_code:
            await self.close(code=4403)
            return

        if not await self._check_redis_available():
            await self.close(code=1011)
            return

        if not await self._acquire_ip_slot():
            await self.close(code=4429)
            return

        auth_result = await self._authenticate_and_connect(room_code, session_key)
        if auth_result is None:
            await self._release_ip_slot()
            await self.close(code=4403)
            return

        self.session_id, self.participant_id, snapshot = auth_result
        self.group_name = lobby_group_name(self.session_id)
        set_log_context(
            session_id=self.session_id,
            participant_id=self.participant_id,
            role="lobby",
        )

        if self.channel_layer is not None:
            try:
                await self.channel_layer.group_add(self.group_name, self.channel_name)
            except Exception as exc:
                logger.warning(
                    "lobby_connect_channel_error session_id=%s error=%s", self.session_id, exc
                )
                await self._release_ip_slot()
                await self.close(code=1011)
                return

        await self.accept_hardened()

        if self.channel_layer is not None:
            try:
                await self.channel_layer.group_send(
                    self.group_name,
                    {"type": "lobby.snapshot", "snapshot": snapshot},
                )
            except Exception as exc:
                logger.warning(
                    "lobby_snapshot_send_error session_id=%s error=%s", self.session_id, exc
                )
                await self.send(
                    text_data=json.dumps({"type": "lobby.snapshot", "snapshot": snapshot})
                )
        else:
            await self.send(text_data=json.dumps({"type": "lobby.snapshot", "snapshot": snapshot}))

    async def disconnect(self, close_code: int) -> None:
        try:
            if self.participant_id is not None and self.session_id is not None:
                snapshot = await self._mark_disconnected(self.session_id, self.participant_id)
                if self.channel_layer is not None and self.group_name is not None:
                    with contextlib.suppress(Exception):
                        await self.channel_layer.group_discard(self.group_name, self.channel_name)
                        if snapshot is not None:
                            await self.channel_layer.group_send(
                                self.group_name,
                                {"type": "lobby.snapshot", "snapshot": snapshot},
                            )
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
            await self.send(
                text_data=json.dumps({"type": "error", "code": exc.code, "msg": exc.message})
            )
            return

        if data.get("type") == "ping":
            await self._refresh_ip_slot()
            await self.send(text_data=json.dumps({"type": "pong", "t": data.get("t")}))

    async def lobby_snapshot(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {
                    "type": "lobby.snapshot",
                    "snapshot": event["snapshot"],
                }
            )
        )

    async def lobby_started(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {
                    "type": "lobby.started",
                    "play_url": event["play_url"],
                }
            )
        )

    async def lobby_kicked(self, event: dict[str, Any]) -> None:
        if self.participant_id == event.get("participant_id"):
            await self.send(text_data=json.dumps({"type": "lobby.kicked"}))
            await self.close(code=4409)

    async def lobby_closed(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {"type": "lobby.closed", "reason": event.get("reason", "host_ended")}
            )
        )
        await self.close(code=4409)

    @database_sync_to_async
    def _authenticate_and_connect(
        self,
        room_code: str,
        session_key: str,
    ) -> tuple[Any, int, dict[str, Any]] | None:
        try:
            game_session = GameSession.objects.get(room_code=room_code)
            participant = PlayerParticipant.objects.get(
                session=game_session,
                session_key=session_key,
            )
        except (GameSession.DoesNotExist, PlayerParticipant.DoesNotExist):
            return None

        participant.connected = True
        participant.save(update_fields=["connected", "last_seen"])
        return game_session.id, participant.id, lobby_snapshot(game_session)

    @database_sync_to_async
    def _mark_disconnected(
        self,
        session_id: Any,
        participant_id: int,
    ) -> dict[str, Any] | None:
        try:
            participant = PlayerParticipant.objects.select_related("session").get(
                pk=participant_id,
                session_id=session_id,
            )
        except PlayerParticipant.DoesNotExist:
            return None

        participant.connected = False
        participant.save(update_fields=["connected", "last_seen"])
        return lobby_snapshot(participant.session)
