"""Domain services for room creation, joining, role claiming, and game start."""

import copy
import logging
import secrets
import unicodedata
from datetime import timedelta
from typing import Any, cast

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.game import environment
from apps.game.broadcast import judge_group_name
from apps.game.generator import generate_initial_state
from apps.game.models import GameEventLog, GameSession, PlayerParticipant

ROOM_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
ROOM_CODE_LENGTH = 6

ROLES_BY_MODE: dict[str, list[str]] = {
    cast(str, GameSession.Mode.THREE_PLAYER): [
        cast(str, PlayerParticipant.Role.HACKER),
        cast(str, PlayerParticipant.Role.ANALYST),
        cast(str, PlayerParticipant.Role.AGENT),
    ],
    cast(str, GameSession.Mode.FOUR_PLAYER): [
        cast(str, PlayerParticipant.Role.HACKER),
        cast(str, PlayerParticipant.Role.ANALYST),
        cast(str, PlayerParticipant.Role.AGENT),
        cast(str, PlayerParticipant.Role.COORDINATOR),
    ],
}


class LobbyError(Exception):
    """Base domain error for lobby operations."""


class InvalidInput(LobbyError):
    """Raised when user-supplied input fails validation."""


class RoomNotFound(LobbyError):
    """Raised when a room code does not match any session."""


class RoomFull(LobbyError):
    """Raised when a room has reached its player capacity."""


class RoomNotJoinable(LobbyError):
    """Raised when a room cannot be joined or modified in its current state."""


class InvalidRole(LobbyError):
    """Raised when a role is not valid for the session mode."""


class RoleTaken(LobbyError):
    """Raised when a role is already claimed by another participant."""


class NotHost(LobbyError):
    """Raised when a non-host attempts a host-only action."""


class CannotStartGame(LobbyError):
    """Raised when start_game preconditions are not met."""


def lobby_group_name(session_id: Any) -> str:
    """Return the Channels group name for a GameSession."""
    return f"lobby_{session_id}"


def _validate_nickname(nickname: str) -> str:
    if not isinstance(nickname, str):
        raise InvalidInput("Nickname must be between 1 and 24 characters.")
    normalized = unicodedata.normalize("NFKC", nickname)
    for ch in normalized:
        if unicodedata.category(ch) in ("Cc", "Cf"):
            raise InvalidInput("Nickname contains forbidden control or formatting characters.")
    clean = normalized.strip()
    if not clean or len(clean) > 24:
        raise InvalidInput("Nickname must be between 1 and 24 characters.")
    return clean


def generate_room_code(max_attempts: int = 20) -> str:
    """Generate a unique 6-character room code using a secure random alphabet."""
    for _ in range(max_attempts):
        code = "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH))
        if not GameSession.objects.filter(room_code=code).exists():
            return code
    raise RuntimeError(f"Failed to generate a unique room code after {max_attempts} attempts.")


def _normalize_mission(mission: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(mission, dict):
        return {"type": "classic"}
    m_type = str(mission.get("type", "classic")).strip().lower()
    if m_type == "system_rescue":
        from apps.game.rescue.schemas import MISSION_SUBJECT_CHOICES

        raw_subj = (
            str(mission.get("subject") or mission.get("topic") or "networking").strip().lower()
        )
        clean_subj = raw_subj if raw_subj in MISSION_SUBJECT_CHOICES else "networking"
        try:
            rounds = int(mission.get("rounds", 5))
        except (TypeError, ValueError):
            rounds = 5
        if rounds not in (3, 5, 7):
            rounds = 5
        return {"type": "system_rescue", "subject": clean_subj, "rounds": rounds}
    if m_type != "education":
        return {"type": "classic"}
    raw_topic = unicodedata.normalize("NFKC", str(mission.get("topic", "") or ""))
    clean_topic = "".join(
        ch for ch in raw_topic if unicodedata.category(ch) not in ("Cc", "Cf")
    ).strip()[:40]
    if not clean_topic:
        clean_topic = "Networking"
    try:
        rounds = int(mission.get("rounds", 5))
    except (TypeError, ValueError):
        rounds = 5
    if rounds not in (3, 5, 7):
        rounds = 5
    relaxed = str(mission.get("relaxed", "")).strip().lower() in ("1", "true", "yes", "on") or bool(
        mission.get("relaxed") is True
    )
    out: dict[str, Any] = {"type": "education", "topic": clean_topic, "rounds": rounds}
    if relaxed:
        out["relaxed"] = True
    return out


def create_room(
    host_session_key: str,
    nickname: str,
    mode: str = cast(str, GameSession.Mode.THREE_PLAYER),
    difficulty: str = cast(str, GameSession.Difficulty.NORMAL),
    mission: dict[str, Any] | None = None,
) -> tuple[GameSession, PlayerParticipant]:
    """Create a new GameSession and its host PlayerParticipant atomically."""
    if not host_session_key:
        raise InvalidInput("Session key is required.")
    clean_nickname = _validate_nickname(nickname)
    if mode not in GameSession.Mode.values:
        raise InvalidInput(f"Invalid mode: {mode}")
    if difficulty not in GameSession.Difficulty.values:
        raise InvalidInput(f"Invalid difficulty: {difficulty}")
    clean_mission = _normalize_mission(mission)

    is_edu = clean_mission.get("type") == "education"
    is_rescue = clean_mission.get("type") == "system_rescue"
    mission_type_choice = (
        GameSession.MissionType.SYSTEM_RESCUE
        if is_rescue
        else (GameSession.MissionType.EDUCATION if is_edu else GameSession.MissionType.CLASSIC)
    )
    topic_label = (
        str(clean_mission.get("subject", ""))[:40]
        if is_rescue
        else (str(clean_mission.get("topic", ""))[:40] if is_edu else "")
    )
    quiz_rounds = int(clean_mission.get("rounds", 0)) if (is_edu or is_rescue) else 0
    with transaction.atomic():
        room_code = generate_room_code()
        session = GameSession.objects.create(
            room_code=room_code,
            mode=mode,
            difficulty=difficulty,
            mission_type=mission_type_choice,
            topic_id=str(clean_mission.get("subject", ""))[:32] if is_rescue else "",
            topic_label=topic_label,
            quiz_rounds=quiz_rounds,
            host_session_key=host_session_key,
            world_state={"mission": clean_mission},
        )
        participant = PlayerParticipant.objects.create(
            session=session,
            session_key=host_session_key,
            nickname=clean_nickname,
        )
    return session, participant


def join_room(
    room_code: str,
    session_key: str,
    nickname: str = "",
) -> tuple[GameSession, PlayerParticipant]:
    """Join an existing room or reclaim an existing participant slot."""
    if not session_key:
        raise InvalidInput("Session key is required.")
    normalized_code = room_code.strip().upper()
    if not normalized_code:
        raise RoomNotFound("Room code is required.")

    with transaction.atomic():
        try:
            session = GameSession.objects.select_for_update().get(room_code=normalized_code)
        except GameSession.DoesNotExist as exc:
            raise RoomNotFound(f"Room '{normalized_code}' not found.") from exc

        existing = PlayerParticipant.objects.filter(
            session=session,
            session_key=session_key,
        ).first()
        if existing is not None:
            if nickname.strip():
                existing.nickname = _validate_nickname(nickname)
                existing.save(update_fields=["nickname", "last_seen"])
            return session, existing

        if session.status != GameSession.Status.WAITING:
            raise RoomNotJoinable("This game has already started or ended.")

        clean_nickname = _validate_nickname(nickname)
        capacity = len(ROLES_BY_MODE[session.mode])
        if session.participants.count() >= capacity:
            raise RoomFull("This room is already full.")

        participant = PlayerParticipant.objects.create(
            session=session,
            session_key=session_key,
            nickname=clean_nickname,
        )
        transaction.on_commit(lambda: broadcast_lobby(session))
    return session, participant


def claim_role(
    session: GameSession,
    participant: PlayerParticipant,
    role: str,
) -> PlayerParticipant:
    """Atomically claim a role for a participant, releasing any prior role."""
    allowed_roles = ROLES_BY_MODE.get(session.mode, [])
    if role not in allowed_roles:
        raise InvalidRole(f"Role '{role}' is not valid for mode {session.mode}.")

    with transaction.atomic():
        locked_session = GameSession.objects.select_for_update().get(pk=session.pk)
        if locked_session.status != GameSession.Status.WAITING:
            raise RoomNotJoinable("Cannot claim roles after the game has started.")

        locked_participant = PlayerParticipant.objects.select_for_update().get(
            pk=participant.pk,
            session=locked_session,
        )
        locked_participant.role = role
        locked_participant.ready = False
        try:
            locked_participant.save(update_fields=["role", "ready", "last_seen"])
        except IntegrityError as exc:
            raise RoleTaken(f"Role '{role}' is already taken.") from exc

        transaction.on_commit(lambda: broadcast_lobby(locked_session))
    return locked_participant


def release_role(session: GameSession, participant: PlayerParticipant) -> PlayerParticipant:
    """Release the participant's currently held role and reset ready."""
    with transaction.atomic():
        locked_session = GameSession.objects.select_for_update().get(pk=session.pk)
        if locked_session.status != GameSession.Status.WAITING:
            raise RoomNotJoinable("Cannot release roles after the game has started.")

        locked_participant = PlayerParticipant.objects.select_for_update().get(
            pk=participant.pk,
            session=locked_session,
        )
        locked_participant.role = None
        locked_participant.ready = False
        locked_participant.save(update_fields=["role", "ready", "last_seen"])
        transaction.on_commit(lambda: broadcast_lobby(locked_session))
    return locked_participant


def set_ready(
    session: GameSession,
    participant: PlayerParticipant,
    ready: bool,
) -> PlayerParticipant:
    """Set a participant's ready state (requires holding a role)."""
    with transaction.atomic():
        locked_session = GameSession.objects.select_for_update().get(pk=session.pk)
        if locked_session.status != GameSession.Status.WAITING:
            raise RoomNotJoinable("Cannot change ready status after the game has started.")

        locked_participant = PlayerParticipant.objects.select_for_update().get(
            pk=participant.pk,
            session=locked_session,
        )
        if not locked_participant.role:
            raise InvalidInput("You must claim a role before marking yourself ready.")

        locked_participant.ready = bool(ready)
        locked_participant.save(update_fields=["ready", "last_seen"])
        transaction.on_commit(lambda: broadcast_lobby(locked_session))
    return locked_participant


def can_start(session: GameSession) -> tuple[bool, list[str]]:
    """Return (allowed, reasons) indicating whether the session can start."""
    reasons: list[str] = []
    if session.status != GameSession.Status.WAITING:
        reasons.append("Game is not in WAITING status.")

    required_roles = ROLES_BY_MODE[session.mode]
    participants = list(session.participants.all())
    claimed_roles = {p.role for p in participants if p.role}
    missing_roles = [r for r in required_roles if r not in claimed_roles]
    if missing_roles:
        reasons.append(f"Missing roles: {', '.join(missing_roles)}.")

    if any(not p.ready for p in participants):
        reasons.append("All players must be ready.")

    return len(reasons) == 0, reasons


def start_game(session: GameSession, host_session_key: str) -> GameSession:
    """Transition a WAITING session to ACTIVE, generate placeholder state, and log start."""
    with transaction.atomic():
        locked_session = GameSession.objects.select_for_update().get(pk=session.pk)
        if locked_session.host_session_key != host_session_key:
            raise NotHost("Only the host can start the game.")

        allowed, reasons = can_start(locked_session)
        if not allowed:
            raise CannotStartGame(" ".join(reasons))

        now = timezone.now()
        duration_seconds = settings.GAME_DURATION_SECONDS[locked_session.mode][
            locked_session.difficulty
        ]
        mission_cfg = (locked_session.world_state or {}).get("mission")
        if isinstance(mission_cfg, dict) and mission_cfg.get("type") == "system_rescue":
            duration_seconds = int(
                getattr(settings, "SYSTEM_RESCUE_DURATION_SECONDS", {}).get(
                    locked_session.difficulty, 900
                )
            )
        elif isinstance(mission_cfg, dict) and mission_cfg.get("type") == "education":
            try:
                edu_rounds = int(mission_cfg.get("rounds", 5))
            except (TypeError, ValueError):
                edu_rounds = 5
            if edu_rounds not in (3, 5, 7):
                edu_rounds = 5
            budget_s = int(settings.HT_QUIZ_BUDGET.get(locked_session.difficulty, 60))
            duration_seconds = edu_rounds * budget_s
            if bool(mission_cfg.get("relaxed", False)):
                duration_seconds *= 2

        locked_session.status = GameSession.Status.ACTIVE
        locked_session.started_at = now
        locked_session.expires_at = now + timedelta(seconds=duration_seconds)
        world_state = generate_initial_state(locked_session)

        if "theme_pack" in world_state:
            locked_session.mission_type = GameSession.MissionType.EDUCATION
            locked_session.topic_id = str(world_state["theme_pack"].get("id", ""))[:32]
            locked_session.topic_label = str(world_state["puzzles"]["quiz"].get("topic", ""))[:40]
            locked_session.quiz_rounds = int(world_state["puzzles"]["quiz"].get("rounds", 0))
            locked_session.theme_pack = world_state["theme_pack"]
            locked_session.questions = world_state["puzzles"]["quiz"]["secrets"]["questions"]
            locked_session.questions_status = GameSession.QuestionsStatus.READY

        started_ms = environment.dt_to_ms(now)
        duration_ms = int(duration_seconds) * 1000
        start_payload: dict[str, Any] = {
            "mode": locked_session.mode,
            "difficulty": locked_session.difficulty,
            "duration_ms": duration_ms,
            "expires_ms": duration_ms,
        }
        if locked_session.mode == GameSession.Mode.FOUR_PLAYER and "environment" in world_state:
            env = world_state["environment"]
            env["heat"]["at_ms"] = started_ms
            env_cfg = environment.get_env_config(locked_session.difficulty)
            next_ms = environment.next_event_ms(env, env_cfg)
            env["next_event_ms"] = next_ms
            locked_session.env_next_at = environment.ms_to_dt(next_ms)
            start_payload["at_ms"] = started_ms
        else:
            locked_session.env_next_at = None

        locked_session.initial_state = copy.deepcopy(world_state)
        locked_session.engine_version = str(getattr(settings, "ENGINE_VERSION", "1"))
        locked_session.world_state = world_state
        locked_session.version += 1
        locked_session.save(
            update_fields=[
                "status",
                "started_at",
                "expires_at",
                "env_next_at",
                "seed",
                "initial_state",
                "engine_version",
                "world_state",
                "version",
                "mission_type",
                "topic_id",
                "topic_label",
                "quiz_rounds",
                "theme_pack",
                "questions",
                "questions_status",
            ]
        )
        GameEventLog.append(
            session=locked_session,
            role="",
            action_type="game_started",
            payload=start_payload,
            result={
                "expires_at": locked_session.expires_at.isoformat(),
            },
            at_ms=0,
        )
        transaction.on_commit(lambda: broadcast_lobby_started(locked_session))
    return locked_session


def kick_participant(
    session: GameSession,
    host_session_key: str,
    participant_id: int,
) -> None:
    """Remove a non-host participant from a WAITING lobby (host only)."""
    with transaction.atomic():
        locked_session = GameSession.objects.select_for_update().get(pk=session.pk)
        if locked_session.host_session_key != host_session_key:
            raise NotHost("Only the host can kick players.")
        if locked_session.status != GameSession.Status.WAITING:
            raise RoomNotJoinable("Cannot kick players after the game has started.")

        target = PlayerParticipant.objects.filter(
            session=locked_session,
            pk=participant_id,
        ).first()
        if target is None:
            raise InvalidInput("Player not found in this room.")
        if target.session_key == locked_session.host_session_key:
            raise InvalidInput("Host cannot kick themselves.")

        target_id = target.id
        target.delete()
        transaction.on_commit(lambda: broadcast_lobby_kicked(locked_session, target_id))
        transaction.on_commit(lambda: broadcast_lobby(locked_session))


def leave_waiting_room(session: GameSession, participant: PlayerParticipant) -> None:
    """Allow a non-host participant to leave a WAITING lobby cleanly."""
    with transaction.atomic():
        locked_session = GameSession.objects.select_for_update().get(pk=session.pk)
        if locked_session.status != GameSession.Status.WAITING:
            raise RoomNotJoinable("Session already started; use active Leave instead.")
        target = PlayerParticipant.objects.filter(
            session=locked_session,
            pk=participant.pk,
        ).first()
        if target is None:
            return
        if target.session_key == locked_session.host_session_key:
            raise InvalidInput("Host cannot leave; use End Session instead.")
        target.delete()
        transaction.on_commit(lambda: broadcast_lobby(locked_session))


def close_waiting_room(session: GameSession, host_session_key: str) -> GameSession:
    """Allow the host to end a WAITING or ACTIVE session at any time."""
    from apps.game.services import end_game

    with transaction.atomic():
        locked_session = GameSession.objects.select_for_update().get(pk=session.pk)
        if locked_session.host_session_key != host_session_key:
            raise NotHost("Only the host can end the session.")
        if locked_session.status == GameSession.Status.ACTIVE:
            end_game(
                locked_session.id,
                str(GameSession.Status.LOST),
                "host_ended",
                broadcast=True,
            )
            locked_session.refresh_from_db()
            return locked_session
        if locked_session.status == GameSession.Status.WAITING:
            locked_session.status = GameSession.Status.LOST
            locked_session.end_reason = "host_ended"
            locked_session.ended_at = timezone.now()
            locked_session.save(update_fields=["status", "end_reason", "ended_at"])
            transaction.on_commit(lambda: broadcast_lobby_closed(locked_session))
        return locked_session


def set_room_mode(
    session: GameSession,
    host_session_key: str,
    mode: str,
) -> GameSession:
    """Switch room mode between 3P and 4P in WAITING lobby (host only)."""
    if mode not in GameSession.Mode.values:
        raise InvalidInput(f"Invalid mode: {mode}")

    with transaction.atomic():
        locked_session = GameSession.objects.select_for_update().get(pk=session.pk)
        if locked_session.host_session_key != host_session_key:
            raise NotHost("Only the host can change room mode.")
        if locked_session.status != GameSession.Status.WAITING:
            raise RoomNotJoinable("Cannot change mode after the game has started.")

        if mode == GameSession.Mode.THREE_PLAYER:
            max_players = len(ROLES_BY_MODE[mode])
            if locked_session.participants.count() > max_players:
                raise InvalidInput("Cannot switch to 3P while 4 players are in the room.")
            PlayerParticipant.objects.filter(
                session=locked_session,
                role=PlayerParticipant.Role.COORDINATOR,
            ).update(role=None, ready=False)

        if locked_session.mode != mode:
            locked_session.mode = mode
            locked_session.save(update_fields=["mode"])
            transaction.on_commit(lambda: broadcast_lobby(locked_session))
    return locked_session


def lobby_snapshot(session: GameSession) -> dict[str, Any]:
    """Return a JSON-serializable lobby snapshot without secrets (judge_token/seed/world_state)."""
    allowed_roles = ROLES_BY_MODE[session.mode]
    participants = list(session.participants.all().order_by("joined_at"))
    claimed_roles = {p.role for p in participants if p.role}
    open_roles = [r for r in allowed_roles if r not in claimed_roles]
    start_allowed, start_reasons = can_start(session)

    return {
        "room_code": session.room_code,
        "mode": session.mode,
        "status": session.status,
        "difficulty": session.difficulty,
        "mission": (session.world_state or {}).get("mission") or {"type": "classic"},
        "roles": allowed_roles,
        "open_roles": open_roles,
        "participants": [
            {
                "id": p.id,
                "nickname": p.nickname,
                "role": p.role,
                "ready": p.ready,
                "connected": p.connected,
                "is_host": p.session_key == session.host_session_key,
            }
            for p in participants
        ],
        "can_start": start_allowed,
        "cannot_start_reasons": start_reasons,
    }


logger = logging.getLogger("apps.lobby.services")


def _safe_lobby_group_send(channel_layer: Any, group: str, message: dict[str, Any]) -> None:
    try:
        async_to_sync(channel_layer.group_send)(group, message)
    except Exception as exc:
        logger.warning(
            "lobby_broadcast_failed group=%s type=%s error=%s",
            group,
            message.get("type"),
            exc,
        )


def broadcast_lobby(session: GameSession) -> None:
    """Broadcast the latest lobby snapshot to all connected lobby sockets."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    _safe_lobby_group_send(
        channel_layer,
        lobby_group_name(session.id),
        {
            "type": "lobby.snapshot",
            "snapshot": lobby_snapshot(session),
        },
    )


def broadcast_lobby_started(session: GameSession) -> None:
    """Broadcast game-start redirect event to lobby sockets and waiting judge sockets."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    _safe_lobby_group_send(
        channel_layer,
        lobby_group_name(session.id),
        {
            "type": "lobby.started",
            "play_url": f"/play/{session.room_code}/",
        },
    )
    _safe_lobby_group_send(
        channel_layer,
        judge_group_name(session.id),
        {
            "type": "judge.started",
            "room_code": session.room_code,
        },
    )


def broadcast_lobby_kicked(session: GameSession, participant_id: int) -> None:
    """Notify a kicked participant over the lobby channel layer."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    _safe_lobby_group_send(
        channel_layer,
        lobby_group_name(session.id),
        {
            "type": "lobby.kicked",
            "participant_id": participant_id,
        },
    )


def broadcast_lobby_closed(session: GameSession, reason: str = "host_ended") -> None:
    """Notify all waiting lobby sockets that the host ended the session."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    _safe_lobby_group_send(
        channel_layer,
        lobby_group_name(session.id),
        {
            "type": "lobby.closed",
            "reason": reason,
        },
    )
