"""Service layer for loading, caching, authorizing, and exporting game replays."""

import copy
import json
import secrets
from typing import Any

import redis
from django.conf import settings
from django.http import HttpRequest

from apps.core.ratelimit import check_fixed_window
from apps.game import projector
from apps.game.broadcast import build_answer_key
from apps.game.models import GameEventLog, GameSession, PlayerParticipant
from apps.game.presence import get_redis_client
from apps.replay.engine import (
    GENESIS_HASH,
    VerificationReport,
    frame_state,
    replay,
    verify_replay,
)
from apps.replay.summary import compute_highlights, compute_summary
from apps.spectate.security import (
    client_ip_from_request,
    is_judge_throttled,
    record_judge_failure,
)

REPLAY_CACHE_PREFIX = "halftruth:replay:"
REPLAY_RATE_PREFIX = "halftruth:replay_rl:"
FINISHED_STATUSES = (GameSession.Status.WON, GameSession.Status.LOST)


class ReplayNotAvailable(Exception):
    """Raised when replay is requested for an unfinished session."""


class ReplayTooLarge(Exception):
    """Raised when a session exceeds REPLAY_MAX_FRAMES."""


def is_finished_session(session: GameSession) -> bool:
    """Return True only when the session has transitioned to WON or LOST."""
    return session.status in FINISHED_STATUSES


def _extract_judge_token(request: HttpRequest, room_code: str) -> tuple[str, bool]:
    """Return `(candidate_token, explicitly_supplied)` from query, header, or session."""
    query_tok = request.GET.get("token", "")
    header_tok = request.META.get("HTTP_X_JUDGE_TOKEN", "")
    if query_tok or header_tok:
        return (query_tok or header_tok), True
    session_tokens = getattr(request, "session", None)
    if session_tokens is not None:
        stored = (session_tokens.get("judge_tokens") or {}).get(room_code, "")
        return str(stored or ""), False
    return "", False


def can_view_replay(request: HttpRequest, session: GameSession) -> bool:
    """Return True if requester is a room participant, valid judge-token holder, or staff."""
    user = getattr(request, "user", None)
    if (
        user is not None
        and getattr(user, "is_authenticated", False)
        and getattr(user, "is_staff", False)
    ):
        return True

    django_session = getattr(request, "session", None)
    session_key = getattr(django_session, "session_key", None)
    if session_key:
        is_participant = PlayerParticipant.objects.filter(
            session=session,
            session_key=session_key,
        ).exists()
        if is_participant:
            return True

    candidate, _ = _extract_judge_token(request, session.room_code)
    if candidate and secrets.compare_digest(candidate, session.judge_token):
        return True

    return False


def authorize_replay_request(
    request: HttpRequest,
    room_code: str,
) -> tuple[GameSession | None, int, str]:
    """Authorize a replay HTTP request: returns `(session, status_code, message)`.

    `status_code` is 200 when granted, otherwise 404 / 409 / 429.
    """
    ip = client_ip_from_request(request)
    if is_judge_throttled(ip):
        return None, 429, "Too many failed attempts."

    normalized = room_code.strip().upper()
    candidate, explicit = _extract_judge_token(request, normalized)

    try:
        session = GameSession.objects.get(room_code=normalized)
    except GameSession.DoesNotExist:
        if explicit:
            record_judge_failure(ip)
        return None, 404, "Not found."

    if not can_view_replay(request, session):
        if explicit:
            record_judge_failure(ip)
            if is_judge_throttled(ip):
                return None, 429, "Too many failed attempts."
        return None, 404, "Not found."

    # Persist valid explicit judge token in Django session so stripped URLs & reloads work
    if candidate and secrets.compare_digest(candidate, session.judge_token):
        django_session = getattr(request, "session", None)
        if django_session is not None:
            session_tokens = dict(django_session.get("judge_tokens") or {})
            if session_tokens.get(session.room_code) != session.judge_token:
                session_tokens[session.room_code] = session.judge_token
                django_session["judge_tokens"] = session_tokens

    if not is_finished_session(session):
        return session, 409, "Replay opens when the game ends."

    return session, 200, ""


def is_replay_rate_limited(request: HttpRequest) -> bool:
    """Enforce per-IP/session REPLAY_RATE_LIMIT_PER_MIN across replay data endpoints."""
    limit = int(getattr(settings, "REPLAY_RATE_LIMIT_PER_MIN", 60))
    if limit <= 0:
        return False
    ip = client_ip_from_request(request)
    sk = getattr(getattr(request, "session", None), "session_key", None) or "anon"
    res = check_fixed_window(
        f"replay_rl:{ip}:{sk}",
        limit=limit,
        window_seconds=60,
        fail_closed=False,
    )
    return not res.allowed


def load_replay_inputs(
    session: GameSession,
) -> tuple[dict[str, Any] | None, list[GameEventLog], list[dict[str, str]]]:
    """Load `initial_state`, ordered event rows, and participant roster for `session`."""
    events = list(
        GameEventLog.objects.filter(session=session)
        .order_by("seq")
        .only(
            "id",
            "seq",
            "role",
            "action_type",
            "payload",
            "result",
            "at_ms",
            "prev_hash",
            "hash",
            "created_at",
        )
    )
    players = [
        {"nickname": row["nickname"], "role": row["role"] or ""}
        for row in PlayerParticipant.objects.filter(session=session)
        .order_by("joined_at")
        .values("nickname", "role")
    ]
    return session.initial_state, events, players


def head_hash_for_events(events: list[GameEventLog]) -> str:
    """Return the latest event row's SHA-256 hash or genesis zero hash if empty."""
    if not events:
        return GENESIS_HASH
    return events[-1].hash or GENESIS_HASH


def replay_cache_key(session_id: Any, head_hash: str) -> str:
    """Return Redis cache key encoding both session ID and current head hash."""
    return f"{REPLAY_CACHE_PREFIX}{session_id}:{head_hash}"


def _build_meta(
    session: GameSession,
    *,
    reason: str | None,
    duration_ms: int,
    original_duration_ms: int,
    base_ms: int,
) -> dict[str, Any]:
    return {
        "room_code": session.room_code,
        "mode": session.mode,
        "difficulty": session.difficulty,
        "status": session.status,
        "reason": reason or "",
        "started_at": session.started_at.isoformat() if session.started_at else None,
        "started_ms": base_ms,
        "ended_at": session.ended_at.isoformat() if session.ended_at else None,
        "duration_ms": duration_ms,
        "original_duration_ms": original_duration_ms,
        "engine_version": session.engine_version,
    }


def _extract_end_reason(events: list[GameEventLog]) -> str | None:
    for ev in reversed(events):
        if ev.action_type in ("game_ended", "game_expired"):
            reason = (ev.payload or {}).get("reason") or (ev.result or {}).get("reason")
            return str(reason) if reason else None
    return None


def get_replay_bundle(session: GameSession) -> dict[str, Any]:
    """Build or retrieve cached replay bundle JSON for a finished `session`."""
    if not is_finished_session(session):
        raise ReplayNotAvailable("Replay opens when the game ends.")

    initial_state, events, players = load_replay_inputs(session)
    max_frames = int(getattr(settings, "REPLAY_MAX_FRAMES", 2000))
    if len(events) > max_frames:
        raise ReplayTooLarge(
            f"Session has {len(events)} events, exceeding REPLAY_MAX_FRAMES={max_frames}."
        )

    head_hash = head_hash_for_events(events)
    cache_key = replay_cache_key(session.id, head_hash)
    cache_ttl = int(getattr(settings, "REPLAY_CACHE_TTL", 3600))

    client = None
    try:
        client = get_redis_client()
        cached_raw = client.get(cache_key)
        if cached_raw:
            return json.loads(cached_raw)
    except (redis.RedisError, json.JSONDecodeError):
        pass
    finally:
        if client is not None:
            client.close()

    replay_result = replay(session, initial_state, events)
    if len(replay_result.frames) > max_frames:
        raise ReplayTooLarge(
            f"Replay produced {len(replay_result.frames)} frames, exceeding limit {max_frames}."
        )

    report = verify_replay(session, events, initial_state)
    end_reason = replay_result.reason or _extract_end_reason(events) or ""
    orig_dur = (
        replay_result.deadline_segments[0]["to_ms"]
        if replay_result.deadline_segments
        else projector.compute_duration_ms(session.mode, session.difficulty)
    )
    final_dur = (
        replay_result.deadline_segments[-1]["to_ms"]
        if replay_result.deadline_segments
        else orig_dur
    )

    meta = _build_meta(
        session,
        reason=end_reason,
        duration_ms=final_dur,
        original_duration_ms=orig_dur,
        base_ms=replay_result.base_ms,
    )
    ak_state = replay_result.final_state or session.world_state or initial_state or {}
    answer_key = build_answer_key(
        ak_state,
        started_at=session.started_at,
        now=session.ended_at,
    )
    summary = compute_summary(
        meta,
        replay_result.frames,
        answer_key,
        ak_state,
        replay_result.deadline_segments,
    )
    highlights = compute_highlights(meta, replay_result.frames, summary)

    bundle = {
        "meta": meta,
        "players": players,
        "integrity": report.to_dict(),
        "frames": replay_result.frames,
        "highlights": highlights,
        "summary": summary,
        "answer_key": answer_key,
        "deadline_segments": replay_result.deadline_segments,
    }

    if cache_ttl > 0:
        write_client = None
        try:
            write_client = get_redis_client()
            write_client.setex(cache_key, cache_ttl, json.dumps(bundle))
        except redis.RedisError:
            pass
        finally:
            if write_client is not None:
                write_client.close()

    return bundle


def get_replay_frame_payload(session: GameSession, frame_index: int) -> dict[str, Any]:
    """Compute and return full state (with secrets) at frame `frame_index` for God View."""
    if not is_finished_session(session):
        raise ReplayNotAvailable("Replay opens when the game ends.")

    initial_state, events, _ = load_replay_inputs(session)
    max_frames = int(getattr(settings, "REPLAY_MAX_FRAMES", 2000))
    if len(events) > max_frames:
        raise ReplayTooLarge(
            f"Session has {len(events)} events, exceeding REPLAY_MAX_FRAMES={max_frames}."
        )

    replay_result = replay(session, initial_state, events)
    if len(replay_result.frames) > max_frames:
        raise ReplayTooLarge(
            f"Replay produced {len(replay_result.frames)} frames, exceeding limit {max_frames}."
        )
    state = frame_state(replay_result, frame_index)
    frame_meta = replay_result.frames[frame_index]
    return {
        "i": frame_index,
        "seq": frame_meta.get("seq"),
        "at_ms": frame_meta.get("at_ms"),
        "state": state,
    }


def build_export_payload(session: GameSession) -> dict[str, Any]:
    """Build self-sufficient forensic export JSON including bundle, state, and hashes."""
    bundle = get_replay_bundle(session)
    initial_state, events, _ = load_replay_inputs(session)
    raw_events = [
        {
            "seq": ev.seq,
            "role": ev.role,
            "action_type": ev.action_type,
            "payload": ev.payload,
            "result": ev.result,
            "at_ms": ev.at_ms,
            "prev_hash": ev.prev_hash,
            "hash": ev.hash,
            "created_at": ev.created_at.isoformat() if ev.created_at else None,
        }
        for ev in events
    ]
    out = copy.deepcopy(bundle)
    out["initial_state"] = copy.deepcopy(initial_state)
    out["raw_events"] = raw_events
    out["final_world_state"] = copy.deepcopy(session.world_state)
    return out


def verify_export_payload(export_data: dict[str, Any]) -> VerificationReport:
    """Re-verify an exported JSON archive completely offline without database access."""
    meta = dict(export_data.get("meta") or {})
    if "final_world_state" in export_data:
        meta["world_state"] = export_data["final_world_state"]
    raw_events = list(export_data.get("raw_events") or [])
    initial_state = export_data.get("initial_state")
    return verify_replay(meta, raw_events, initial_state)
