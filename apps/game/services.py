"""Game lifecycle, deadline, environment settlement, and end_game domain services."""

import logging
import secrets
from datetime import datetime, timedelta
from typing import Any, cast

from channels.layers import get_channel_layer
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.core.prom_metrics import record_game_ended
from apps.game import environment, rules
from apps.game.broadcast import (
    _safe_group_send,
    broadcast_state,
    game_group_name,
    judge_group_name,
    role_group_name,
    roles_for_mode,
)
from apps.game.models import GameEventLog, GameSession, PlayerParticipant
from apps.game.presence import build_players_presence

logger = logging.getLogger("apps.game.services")

VALID_RESULTS = (GameSession.Status.WON, GameSession.Status.LOST)
VALID_END_REASONS = ("completed", "strikes", "timeout", "abandoned", "cleanup", "host_ended")

# Backward-compatible alias for earlier phases
spectate_group_name = judge_group_name


def _relative_at_ms(session: GameSession, now: datetime) -> int:
    """Return non-negative milliseconds elapsed since `session.started_at` (0 if unset)."""
    if session.started_at is None:
        return 0
    return max(0, environment.dt_to_ms(now) - environment.dt_to_ms(session.started_at))


def remaining_ms(session: GameSession, now: datetime | None = None) -> int:
    """Return clamped remaining milliseconds until session.expires_at."""
    if session.expires_at is None:
        return 0
    current = timezone.now() if now is None else now
    delta_ms = int((session.expires_at - current).total_seconds() * 1000)
    return max(0, delta_ms)


def settle_if_expired(session: GameSession) -> GameSession:
    """If an ACTIVE session has passed expires_at, end it as LOST/timeout and refresh."""
    if (
        session.status == GameSession.Status.ACTIVE
        and session.expires_at is not None
        and timezone.now() >= session.expires_at
        and end_game(session.id, cast(str, GameSession.Status.LOST), "timeout")
    ):
        session.refresh_from_db()
    return session


def team_env_event_payload(ev: dict[str, Any]) -> dict[str, Any]:
    """Return a role-safe, number-free team event payload for a settled environment event."""
    ev_type = ev["type"]
    if ev_type == "env_overheat":
        return {
            "type": "event",
            "kind": "env_overheat",
            "by": "system",
            "summary": "SYSTEM OVERHEAT — lockout engaged",
            "feedback": {},
        }
    if ev_type == "env_lockout_end":
        return {
            "type": "event",
            "kind": "env_lockout_end",
            "by": "system",
            "summary": "Systems back online",
            "feedback": {},
        }
    return {
        "type": "event",
        "kind": ev_type,
        "by": "system",
        "summary": ev_type,
        "feedback": {},
    }


def end_game(
    session_id: Any,
    result: str,
    reason: str,
    *,
    broadcast: bool = True,
) -> bool:
    """Idempotently transition an ACTIVE session to WON/LOST and broadcast after commit."""
    if result not in VALID_RESULTS:
        raise ValueError(f"Invalid game result '{result}'.")
    if reason not in VALID_END_REASONS:
        raise ValueError(f"Invalid end reason '{reason}'.")

    with transaction.atomic():
        session = GameSession.objects.select_for_update().get(id=session_id)
        if session.status != GameSession.Status.ACTIVE:
            return False

        now = timezone.now()
        at_ms = _relative_at_ms(session, now)
        session.status = result
        session.end_reason = reason
        session.ended_at = now
        session.env_next_at = None
        update_fields = ["status", "end_reason", "ended_at", "env_next_at", "version"]
        if isinstance(session.world_state, dict) and isinstance(
            session.world_state.get("environment"), dict
        ):
            ws = dict(session.world_state)
            env = dict(ws["environment"])
            if env.get("next_event_ms") is not None:
                env["next_event_ms"] = None
                ws["environment"] = env
                session.world_state = ws
                update_fields.append("world_state")
        session.version += 1
        session.save(update_fields=update_fields)

        event_row = GameEventLog.append(
            session=session,
            role="",
            action_type="game_ended",
            payload={"result": result, "reason": reason, "at_ms": at_ms},
            result={"result": result, "reason": reason, "ended_at": now.isoformat()},
            at_ms=at_ms,
        )

        duration_s = (
            round((now - session.started_at).total_seconds(), 3)
            if session.started_at is not None
            else 0.0
        )
        strikes = session.world_state.get("strikes", 0)
        logger.info(
            "game_ended session_id=%s room_code=%s result=%s reason=%s duration_s=%s strikes=%s",
            session.id,
            session.room_code,
            result,
            reason,
            duration_s,
            strikes,
        )
        record_game_ended(session.mode, result, reason)

        if broadcast:
            final_rem = 0 if reason == "timeout" else remaining_ms(session, now=now)
            transaction.on_commit(
                lambda: broadcast_state(
                    session,
                    server_now=now,
                    judge_events=[event_row],
                    rem_ms=final_rem,
                    end_result=result,
                    end_reason=reason,
                )
            )
        return True


def leave_active_session(session_id: Any, participant_id: int) -> bool:
    """Detach a non-host participant from an active or finished session and broadcast presence."""
    with transaction.atomic():
        session = GameSession.objects.select_for_update().get(id=session_id)
        participant = PlayerParticipant.objects.filter(
            session=session,
            pk=participant_id,
        ).first()
        if participant is None:
            return False
        if participant.session_key == session.host_session_key:
            raise ValueError("Host cannot leave; use End Session instead.")

        nickname = participant.nickname
        role = participant.role or "operator"
        retired_key = f"left-{participant.id}-{secrets.token_hex(8)}"[:64]
        participant.connected = False
        participant.session_key = retired_key
        participant.save(update_fields=["connected", "session_key"])

        now = timezone.now()

        def _notify() -> None:
            layer = get_channel_layer()
            if layer is None:
                return
            players = build_players_presence(session, now=now)
            _safe_group_send(
                layer,
                game_group_name(session.id),
                {"type": "game.presence", "players": players},
            )
            _safe_group_send(
                layer,
                game_group_name(session.id),
                {
                    "type": "game.event",
                    "payload": {
                        "type": "event",
                        "kind": "player_left",
                        "by": role,
                        "summary": f"{nickname} ({role}) left the mission",
                        "feedback": {},
                    },
                },
            )
            _safe_group_send(
                layer,
                judge_group_name(session.id),
                {"type": "presence.update", "players": players},
            )

        transaction.on_commit(_notify)
        return True


def apply_deadline_extension(
    session: GameSession,
    seconds: int,
    reason: str,
    *,
    now: datetime | None = None,
    world_state: dict[str, Any] | None = None,
    bump_version: bool = True,
) -> tuple[int, GameEventLog]:
    """Extend a locked ACTIVE session's deadline in-transaction without saving or broadcasting."""
    if seconds <= 0:
        raise ValueError("Extension seconds must be positive.")
    if session.status != GameSession.Status.ACTIVE or session.expires_at is None:
        raise ValueError("Only ACTIVE sessions with a deadline can be extended.")

    max_cap = int(settings.GAME_MAX_TOTAL_EXTENSION_SECONDS)
    target_state = dict(session.world_state) if world_state is None else world_state
    meta = dict(target_state.get("meta", {}))
    already_extended = int(meta.get("extended_seconds", 0))
    allowance = max_cap - already_extended
    if allowance <= 0:
        raise ValueError("Maximum deadline extension cap already reached.")

    applied = min(int(seconds), allowance)
    current = timezone.now() if now is None else now
    old_expires = session.expires_at
    new_expires = old_expires + timedelta(seconds=applied)
    session.expires_at = new_expires
    meta["extended_seconds"] = already_extended + applied
    target_state["meta"] = meta
    if world_state is None:
        session.world_state = target_state
    if bump_version:
        session.version += 1

    at_ms = _relative_at_ms(session, current)
    started_ms = (
        environment.dt_to_ms(session.started_at)
        if session.started_at is not None
        else environment.dt_to_ms(current)
    )
    delta_ms = environment.dt_to_ms(new_expires) - environment.dt_to_ms(old_expires)
    expires_ms = max(0, environment.dt_to_ms(new_expires) - started_ms)

    event_row = GameEventLog.append(
        session=session,
        role="",
        action_type="deadline_extended",
        payload={
            "seconds": applied,
            "delta_ms": delta_ms,
            "expires_ms": expires_ms,
            "reason": reason,
        },
        result={"expires_at": new_expires.isoformat()},
        at_ms=at_ms,
    )
    logger.info(
        "deadline_extended session_id=%s room_code=%s seconds=%s total_extended=%s reason=%s",
        session.id,
        session.room_code,
        applied,
        meta["extended_seconds"],
        reason,
    )
    return applied, event_row


def extend_deadline(session_id: Any, seconds: int, reason: str) -> datetime:
    """Extend an ACTIVE session's deadline up to GAME_MAX_TOTAL_EXTENSION_SECONDS."""
    if seconds <= 0:
        raise ValueError("Extension seconds must be positive.")

    with transaction.atomic():
        session = GameSession.objects.select_for_update().get(id=session_id)
        now = timezone.now()
        _, event_row = apply_deadline_extension(
            session,
            seconds,
            reason,
            now=now,
            bump_version=True,
        )
        session.save(update_fields=["expires_at", "world_state", "version"])

        rem_ms = remaining_ms(session, now=now)
        transaction.on_commit(
            lambda: broadcast_state(
                session,
                server_now=now,
                judge_events=[event_row],
                rem_ms=rem_ms,
            )
        )
        return session.expires_at


def apply_deadline_shortening(
    session: GameSession,
    seconds: int,
    reason: str = "strike",
    now: datetime | None = None,
) -> tuple[datetime | None, GameEventLog | None]:
    """Shorten a locked ACTIVE session's deadline and log a deadline_shortened event."""
    if session.expires_at is None or seconds <= 0:
        return session.expires_at, None
    current = timezone.now() if now is None else now
    old_expires = session.expires_at
    new_expires = max(current, old_expires - timedelta(seconds=int(seconds)))
    session.expires_at = new_expires

    at_ms = _relative_at_ms(session, current)
    started_ms = (
        environment.dt_to_ms(session.started_at)
        if session.started_at is not None
        else environment.dt_to_ms(current)
    )
    delta_ms = environment.dt_to_ms(new_expires) - environment.dt_to_ms(old_expires)
    expires_ms = max(0, environment.dt_to_ms(new_expires) - started_ms)

    event_row = GameEventLog.append(
        session=session,
        role="",
        action_type="deadline_shortened",
        payload={
            "seconds": int(seconds),
            "delta_ms": delta_ms,
            "expires_ms": expires_ms,
            "reason": reason,
        },
        result={"expires_at": new_expires.isoformat()},
        at_ms=at_ms,
    )
    logger.info(
        "deadline_shortened session_id=%s room_code=%s seconds=%s reason=%s new_expires_at=%s",
        session.id,
        session.room_code,
        seconds,
        reason,
        new_expires.isoformat(),
    )
    return session.expires_at, event_row


def shorten_deadline(
    session: GameSession,
    seconds: int,
    reason: str = "strike",
    now: datetime | None = None,
) -> datetime | None:
    """Shorten an already-locked ACTIVE session's deadline (never below `now`)."""
    new_expires, _ = apply_deadline_shortening(session, seconds, reason=reason, now=now)
    return new_expires


def settle_environment(
    session_id: Any,
    *,
    now: datetime | None = None,
) -> tuple[int, bool]:
    """Deterministically settle pending 4P environment events for `session_id`.

    Idempotent under concurrency via row lock. Returns `(events_logged, did_end_game)`.
    """
    with transaction.atomic():
        session = GameSession.objects.select_for_update().get(id=session_id)
        if (
            session.status != GameSession.Status.ACTIVE
            or session.mode != GameSession.Mode.FOUR_PLAYER
            or "environment" not in session.world_state
        ):
            return 0, False

        current = timezone.now() if now is None else now
        now_ms = environment.dt_to_ms(current)
        started_ms = (
            environment.dt_to_ms(session.started_at) if session.started_at is not None else now_ms
        )
        config = environment.get_env_config(session.difficulty)
        new_state, env_events = environment.settle(session.world_state, config, now_ms)

        if not env_events:
            next_ms = new_state.get("environment", {}).get("next_event_ms")
            expected_next_at = environment.ms_to_dt(next_ms)
            if session.env_next_at != expected_next_at:
                session.env_next_at = expected_next_at
                session.save(update_fields=["env_next_at"])
            return 0, False

        logged_rows: list[GameEventLog] = []
        team_msgs: list[dict[str, Any]] = []
        for ev in env_events:
            rel_ev_ms = max(0, int(ev["at_ms"]) - started_ms)
            row = GameEventLog.append(
                session=session,
                role="",
                action_type=ev["type"],
                payload=dict(ev),
                result={"at_ms": ev["at_ms"]},
                at_ms=rel_ev_ms,
            )
            logged_rows.append(row)
            team_msgs.append(team_env_event_payload(ev))

        session.world_state = new_state
        outcome = rules.check_outcome(new_state)

        if outcome == GameSession.Status.LOST:
            lost_status = cast(str, GameSession.Status.LOST)
            session.env_next_at = None
            if isinstance(new_state.get("environment"), dict):
                new_state["environment"]["next_event_ms"] = None
            session.save(update_fields=["world_state", "env_next_at"])
            end_game(session.id, lost_status, "strikes", broadcast=False)
            session.refresh_from_db()
            end_row = session.events.order_by("-seq").first()
            judge_batch = list(logged_rows)
            if end_row is not None:
                judge_batch.append(end_row)
            rem_ms = remaining_ms(session, now=current)
            transaction.on_commit(
                lambda: broadcast_state(
                    session,
                    server_now=current,
                    team_events=team_msgs,
                    judge_events=judge_batch,
                    rem_ms=rem_ms,
                    end_result=lost_status,
                    end_reason="strikes",
                )
            )
            return len(logged_rows), True

        next_ms = new_state.get("environment", {}).get("next_event_ms")
        session.env_next_at = environment.ms_to_dt(next_ms)
        session.version += 1
        session.save(update_fields=["world_state", "version", "env_next_at"])

        transaction.on_commit(
            lambda: broadcast_state(
                session,
                server_now=current,
                team_events=team_msgs,
                judge_events=logged_rows,
            )
        )
        return len(logged_rows), False


__all__ = [
    "apply_deadline_extension",
    "apply_deadline_shortening",
    "end_game",
    "extend_deadline",
    "game_group_name",
    "judge_group_name",
    "remaining_ms",
    "role_group_name",
    "roles_for_mode",
    "settle_environment",
    "shorten_deadline",
    "spectate_group_name",
    "team_env_event_payload",
]
