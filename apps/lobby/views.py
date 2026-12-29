"""HTTP views for room creation, joining, and lobby management."""

import json
import secrets
from typing import Any

from django.conf import settings
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.core.ratelimit import (
    check_fixed_window,
    check_fixed_window_readonly,
    client_ip_from_request,
    get_active_ip_room_count,
    track_ip_room,
)
from apps.game.broadcast import broadcast_judge_revoke
from apps.game.models import GameSession, PlayerParticipant
from apps.lobby.services import (
    ROLES_BY_MODE,
    CannotStartGame,
    LobbyError,
    NotHost,
    RoleTaken,
    RoomNotFound,
    claim_role,
    close_waiting_room,
    create_room,
    join_room,
    kick_participant,
    leave_waiting_room,
    lobby_snapshot,
    release_role,
    set_ready,
    set_room_mode,
    start_game,
)


def _ensure_session_key(request: HttpRequest) -> str:
    if not request.session.session_key:
        request.session.create()
    return request.session.session_key or ""


def _cycle_session_key_preserving_membership(request: HttpRequest, old_key: str) -> str:
    """Rotate session key inside an atomic block and migrate existing room memberships."""
    request.session.cycle_key()
    new_key = request.session.session_key or ""
    if old_key and new_key and new_key != old_key:
        GameSession.objects.filter(host_session_key=old_key).update(host_session_key=new_key)
        PlayerParticipant.objects.filter(session_key=old_key).update(session_key=new_key)
    return new_key


def _parse_body(request: HttpRequest) -> dict[str, Any]:
    if request.content_type and "application/json" in request.content_type:
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
            return data if isinstance(data, dict) else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
    return dict(request.POST.items())


def _get_session_and_participant(
    room_code: str,
    session_key: str,
) -> tuple[GameSession | None, PlayerParticipant | None]:
    normalized = room_code.strip().upper()
    try:
        game_session = GameSession.objects.get(room_code=normalized)
    except GameSession.DoesNotExist:
        return None, None
    participant = PlayerParticipant.objects.filter(
        session=game_session,
        session_key=session_key,
    ).first()
    return game_session, participant


def _get_active_membership(session_key: str) -> dict[str, Any] | None:
    if not session_key:
        return None
    existing = (
        PlayerParticipant.objects.select_related("session")
        .filter(
            session_key=session_key,
            session__status__in=[GameSession.Status.WAITING, GameSession.Status.ACTIVE],
        )
        .order_by("-joined_at")
        .first()
    )
    if existing is None:
        return None
    target_url = (
        reverse("play_placeholder", kwargs={"room_code": existing.session.room_code})
        if existing.session.status == GameSession.Status.ACTIVE and existing.role
        else reverse("room_lobby", kwargs={"room_code": existing.session.room_code})
    )
    return {
        "room_code": existing.session.room_code,
        "status": existing.session.status,
        "role": existing.role,
        "nickname": existing.nickname,
        "target_url": target_url,
    }


def _render_non_participant_room_entry(
    request: HttpRequest,
    session_key: str,
    game_session: GameSession | None,
    room_code: str,
) -> HttpResponse:
    """Route a visitor who is not yet a participant in `room_code` without mutating seats."""
    if game_session is None:
        return render(
            request,
            "lobby/session.html",
            {
                "join_error": f"Room '{room_code}' not found.",
                "prefill_code": room_code,
                "active_membership": _get_active_membership(session_key),
                "modes": GameSession.Mode.choices,
                "difficulties": GameSession.Difficulty.choices,
            },
            status=404,
        )

    if game_session.status == GameSession.Status.ACTIVE:
        return render(
            request,
            "lobby/room_blocked.html",
            {"game_session": game_session, "reason": "active"},
            status=403,
        )
    if game_session.status in (GameSession.Status.WON, GameSession.Status.LOST):
        return render(
            request,
            "lobby/room_blocked.html",
            {
                "game_session": game_session,
                "reason": "finished",
                "can_replay": bool(request.user.is_authenticated and request.user.is_staff),
            },
            status=403,
        )
    capacity = len(ROLES_BY_MODE[game_session.mode])
    if game_session.participants.count() >= capacity:
        return render(
            request,
            "lobby/room_blocked.html",
            {"game_session": game_session, "reason": "full"},
            status=409,
        )
    return redirect(f"{reverse('session_entry')}?code={game_session.room_code}")


@require_GET
def landing(request: HttpRequest) -> HttpResponse:
    """Render the landing page, or route ?code= share links safely without joining on GET."""
    prefill_code = request.GET.get("code", "").strip().upper()
    if prefill_code:
        existing_key = request.session.session_key or ""
        game_session, participant = _get_session_and_participant(prefill_code, existing_key)
        if participant is not None and game_session is not None:
            return redirect("room_lobby", room_code=game_session.room_code)
        return _render_non_participant_room_entry(request, existing_key, game_session, prefill_code)

    session_key = _ensure_session_key(request)
    open_seat = request.GET.get("seat") == "1"
    active_membership = _get_active_membership(session_key)
    return render(
        request,
        "lobby/landing.html",
        {
            "prefill_code": "",
            "open_seat": open_seat,
            "join_error": "",
            "active_membership": active_membership,
            "modes": GameSession.Mode.choices,
            "difficulties": GameSession.Difficulty.choices,
        },
    )


@require_GET
def mission_select(request: HttpRequest) -> HttpResponse:
    """Render Step 1 of 3: Choose your mission (Education vs Classic)."""
    _ensure_session_key(request)
    return render(request, "lobby/mission.html")


@require_GET
def session_entry(request: HttpRequest) -> HttpResponse:
    """Render Step 2 of 3: Dedicated Create Room / Join Room page."""
    session_key = _ensure_session_key(request)
    prefill_code = request.GET.get("code", "").strip().upper()
    active_membership = None
    if session_key:
        existing = (
            PlayerParticipant.objects.select_related("session")
            .filter(
                session_key=session_key,
                session__status__in=[GameSession.Status.WAITING, GameSession.Status.ACTIVE],
            )
            .order_by("-joined_at")
            .first()
        )
        if existing is not None:
            target_url = (
                reverse("play_placeholder", kwargs={"room_code": existing.session.room_code})
                if existing.session.status == GameSession.Status.ACTIVE and existing.role
                else reverse("room_lobby", kwargs={"room_code": existing.session.room_code})
            )
            active_membership = {
                "room_code": existing.session.room_code,
                "status": existing.session.status,
                "role": existing.role,
                "nickname": existing.nickname,
                "target_url": target_url,
            }
    return render(
        request,
        "lobby/session.html",
        {
            "prefill_code": prefill_code,
            "active_membership": active_membership,
            "modes": GameSession.Mode.choices,
            "difficulties": GameSession.Difficulty.choices,
        },
    )


@require_GET
def how_to_play(request: HttpRequest) -> HttpResponse:
    """Render the How to Play briefing page."""
    _ensure_session_key(request)
    return render(request, "lobby/how_to_play.html")


@require_GET
def roles_overview(request: HttpRequest) -> HttpResponse:
    """Render the dedicated 4-Role Showcase and Console Inspection page."""
    _ensure_session_key(request)
    initial_role = request.GET.get("role", "").strip().lower()
    if initial_role not in {"hacker", "analyst", "agent", "coordinator"}:
        initial_role = ""
    return render(request, "lobby/roles.html", {"initial_role": initial_role})


@require_GET
def solo_practice(request: HttpRequest) -> HttpResponse:
    """Render the dedicated 15-second solo defusal practice page."""
    _ensure_session_key(request)
    return render(request, "lobby/practice.html")


@require_POST
def room_create(request: HttpRequest) -> HttpResponse:
    """Create a new room and redirect the host to the lobby."""
    ip = client_ip_from_request(request)
    create_limit = int(getattr(settings, "ROOM_CREATE_LIMIT_PER_HOUR", 10))
    rl = check_fixed_window(
        f"create:{ip}",
        limit=create_limit,
        window_seconds=3600,
        fail_closed=False,
    )
    if not rl.allowed:
        resp = render(
            request,
            "lobby/session.html",
            {
                "create_error": "Too many rooms created from this network. Try again shortly.",
                "modes": GameSession.Mode.choices,
                "difficulties": GameSession.Difficulty.choices,
            },
            status=429,
        )
        resp["Retry-After"] = str(max(1, rl.retry_after))
        return resp

    max_active = int(getattr(settings, "ROOM_CREATE_MAX_ACTIVE_PER_IP", 3))
    if get_active_ip_room_count(ip) >= max_active:
        session_key = _ensure_session_key(request)
        resp = render(
            request,
            "lobby/session.html",
            {
                "active_room_popup": True,
                "active_membership": _get_active_membership(session_key),
                "modes": GameSession.Mode.choices,
                "difficulties": GameSession.Difficulty.choices,
            },
            status=429,
        )
        resp["Retry-After"] = "60"
        return resp

    old_key = request.session.session_key or ""
    session_key = _ensure_session_key(request)
    nickname = request.POST.get("nickname", "")
    mode = request.POST.get("mode", GameSession.Mode.THREE_PLAYER)
    difficulty = request.POST.get("difficulty", GameSession.Difficulty.NORMAL)
    mission = {
        "type": request.POST.get("mission_type", "classic"),
        "subject": request.POST.get("mission_subject", ""),
        "topic": request.POST.get("mission_topic", ""),
        "rounds": request.POST.get("mission_rounds", "5"),
        "relaxed": request.POST.get("mission_relaxed", ""),
    }

    try:
        with transaction.atomic():
            game_session, _ = create_room(
                host_session_key=session_key,
                nickname=nickname,
                mode=mode,
                difficulty=difficulty,
                mission=mission,
            )
            if old_key:
                _cycle_session_key_preserving_membership(request, old_key)
    except LobbyError as exc:
        return render(
            request,
            "lobby/session.html",
            {
                "create_error": str(exc),
                "modes": GameSession.Mode.choices,
                "difficulties": GameSession.Difficulty.choices,
            },
            status=400,
        )

    track_ip_room(ip, game_session.room_code)
    return redirect("room_lobby", room_code=game_session.room_code)


@require_POST
def room_join(request: HttpRequest) -> HttpResponse:
    """Join an existing room by code and redirect to the lobby."""
    ip = client_ip_from_request(request)
    room_code = request.POST.get("room_code", "")
    nickname = request.POST.get("nickname", "")
    prefill = room_code.strip().upper()

    join_limit = int(getattr(settings, "ROOM_JOIN_LIMIT_PER_10M", 30))
    rl_join = check_fixed_window(
        f"join:{ip}",
        limit=join_limit,
        window_seconds=600,
        fail_closed=False,
    )
    if not rl_join.allowed:
        resp = render(
            request,
            "lobby/session.html",
            {
                "join_error": "Too many join attempts. Please wait and try again.",
                "prefill_code": prefill,
                "modes": GameSession.Mode.choices,
                "difficulties": GameSession.Difficulty.choices,
            },
            status=429,
        )
        resp["Retry-After"] = str(max(1, rl_join.retry_after))
        return resp

    unknown_limit = int(getattr(settings, "ROOM_JOIN_UNKNOWN_LIMIT_PER_10M", 8))
    rl_unknown = check_fixed_window_readonly(
        f"join_unknown:{ip}",
        limit=unknown_limit,
        window_seconds=600,
        fail_closed=False,
    )
    if not rl_unknown.allowed:
        resp = render(
            request,
            "lobby/session.html",
            {
                "join_error": "Too many failed room lookups. Please wait and try again.",
                "prefill_code": prefill,
                "modes": GameSession.Mode.choices,
                "difficulties": GameSession.Difficulty.choices,
            },
            status=429,
        )
        resp["Retry-After"] = str(max(1, rl_unknown.retry_after))
        return resp

    old_key = request.session.session_key or ""
    session_key = _ensure_session_key(request)

    try:
        with transaction.atomic():
            was_participant = False
            if old_key:
                was_participant = PlayerParticipant.objects.filter(
                    session__room_code=prefill,
                    session_key=old_key,
                ).exists()
            game_session, _ = join_room(
                room_code=room_code,
                session_key=session_key,
                nickname=nickname,
            )
            if old_key and not was_participant:
                _cycle_session_key_preserving_membership(request, old_key)
    except RoomNotFound as exc:
        check_fixed_window(
            f"join_unknown:{ip}",
            limit=unknown_limit,
            window_seconds=600,
            fail_closed=False,
        )
        return render(
            request,
            "lobby/session.html",
            {
                "join_error": str(exc),
                "prefill_code": prefill,
                "modes": GameSession.Mode.choices,
                "difficulties": GameSession.Difficulty.choices,
            },
            status=400,
        )
    except LobbyError as exc:
        return render(
            request,
            "lobby/session.html",
            {
                "join_error": str(exc),
                "prefill_code": prefill,
                "modes": GameSession.Mode.choices,
                "difficulties": GameSession.Difficulty.choices,
            },
            status=400,
        )

    return redirect("room_lobby", room_code=game_session.room_code)


def _check_lobby_session_ratelimit(session_key: str) -> JsonResponse | None:
    limit = int(getattr(settings, "LOBBY_ACTION_LIMIT_PER_MIN", 60))
    rl = check_fixed_window(
        f"lobby_act:{session_key}",
        limit=limit,
        window_seconds=60,
        fail_closed=False,
    )
    if not rl.allowed:
        resp = JsonResponse({"error": "Too many lobby actions. Slow down."}, status=429)
        resp["Retry-After"] = str(max(1, rl.retry_after))
        return resp
    return None


@require_GET
def room_lobby(request: HttpRequest, room_code: str) -> HttpResponse:
    """Render the live lobby page for participants, or redirect non-participants to join."""
    session_key = _ensure_session_key(request)
    normalized = room_code.strip().upper()
    game_session, participant = _get_session_and_participant(normalized, session_key)

    if game_session is None or participant is None:
        return _render_non_participant_room_entry(request, session_key, game_session, normalized)

    if game_session.status != GameSession.Status.WAITING:
        return redirect("play_placeholder", room_code=game_session.room_code)

    snapshot = lobby_snapshot(game_session)
    is_host = game_session.host_session_key == session_key

    return render(
        request,
        "lobby/room.html",
        {
            "game_session": game_session,
            "participant": participant,
            "is_host": is_host,
            "snapshot": snapshot,
        },
    )


@require_GET
def room_snapshot(request: HttpRequest, room_code: str) -> JsonResponse:
    """Return the current lobby snapshot JSON for polling fallback."""
    session_key = _ensure_session_key(request)
    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None:
        return JsonResponse({"error": "Not a participant in this room."}, status=403)

    data = lobby_snapshot(game_session)
    if game_session.status != GameSession.Status.WAITING:
        data["play_url"] = reverse("play_placeholder", kwargs={"room_code": game_session.room_code})
    return JsonResponse(data)


@require_POST
def room_role(request: HttpRequest, room_code: str) -> JsonResponse:
    """Claim or release a role for the current participant."""
    session_key = _ensure_session_key(request)
    rl_resp = _check_lobby_session_ratelimit(session_key)
    if rl_resp is not None:
        return rl_resp

    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None:
        return JsonResponse({"error": "Not a participant in this room."}, status=403)

    body = _parse_body(request)
    action = str(body.get("action", "")).strip().lower()
    role = str(body.get("role", "")).strip().lower()

    try:
        if action == "release" or (not role and action != "claim"):
            release_role(game_session, participant)
        else:
            claim_role(game_session, participant, role)
    except RoleTaken as exc:
        return JsonResponse({"error": str(exc)}, status=409)
    except LobbyError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse({"ok": True, "snapshot": lobby_snapshot(game_session)})


@require_POST
def room_ready(request: HttpRequest, room_code: str) -> JsonResponse:
    """Toggle or set the ready state for the current participant."""
    session_key = _ensure_session_key(request)
    rl_resp = _check_lobby_session_ratelimit(session_key)
    if rl_resp is not None:
        return rl_resp

    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None:
        return JsonResponse({"error": "Not a participant in this room."}, status=403)

    body = _parse_body(request)
    if "ready" in body:
        raw_ready = body["ready"]
        if isinstance(raw_ready, bool):
            target_ready = raw_ready
        else:
            target_ready = str(raw_ready).strip().lower() in ("true", "1", "yes", "on")
    else:
        target_ready = not participant.ready

    try:
        set_ready(game_session, participant, target_ready)
    except LobbyError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse({"ok": True, "snapshot": lobby_snapshot(game_session)})


@require_POST
def room_start(request: HttpRequest, room_code: str) -> JsonResponse:
    """Start the game (host only)."""
    session_key = _ensure_session_key(request)
    rl_resp = _check_lobby_session_ratelimit(session_key)
    if rl_resp is not None:
        return rl_resp

    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None:
        return JsonResponse({"error": "Not a participant in this room."}, status=403)

    try:
        started_session = start_game(game_session, session_key)
    except NotHost as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except (CannotStartGame, LobbyError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    play_url = reverse("play_placeholder", kwargs={"room_code": started_session.room_code})
    return JsonResponse({"ok": True, "play_url": play_url})


@require_POST
def room_kick(request: HttpRequest, room_code: str) -> JsonResponse:
    """Kick a non-host participant from the lobby (host only)."""
    session_key = _ensure_session_key(request)
    rl_resp = _check_lobby_session_ratelimit(session_key)
    if rl_resp is not None:
        return rl_resp

    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None:
        return JsonResponse({"error": "Not a participant in this room."}, status=403)

    body = _parse_body(request)
    try:
        target_id = int(body.get("participant_id", 0))
    except (TypeError, ValueError):
        return JsonResponse({"error": "Invalid participant_id."}, status=400)

    try:
        kick_participant(game_session, session_key, target_id)
    except NotHost as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except LobbyError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse({"ok": True, "snapshot": lobby_snapshot(game_session)})


@require_POST
def room_mode(request: HttpRequest, room_code: str) -> JsonResponse:
    """Switch room mode (3P / 4P) in WAITING lobby (host only)."""
    session_key = _ensure_session_key(request)
    rl_resp = _check_lobby_session_ratelimit(session_key)
    if rl_resp is not None:
        return rl_resp

    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None:
        return JsonResponse({"error": "Not a participant in this room."}, status=403)

    body = _parse_body(request)
    mode = str(body.get("mode", "")).strip()
    try:
        updated = set_room_mode(game_session, session_key, mode)
    except NotHost as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except LobbyError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse({"ok": True, "snapshot": lobby_snapshot(updated)})


@require_POST
def room_end(request: HttpRequest, room_code: str) -> JsonResponse:
    """End the waiting or active session immediately (host only)."""
    session_key = _ensure_session_key(request)
    rl_resp = _check_lobby_session_ratelimit(session_key)
    if rl_resp is not None:
        return rl_resp

    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None:
        return JsonResponse({"error": "Not a participant in this room."}, status=403)

    try:
        close_waiting_room(game_session, session_key)
    except NotHost as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except LobbyError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse({"ok": True, "redirect_url": "/"})


@require_POST
def room_leave(request: HttpRequest, room_code: str) -> JsonResponse:
    """Leave a WAITING lobby (non-host participants only)."""
    session_key = _ensure_session_key(request)
    rl_resp = _check_lobby_session_ratelimit(session_key)
    if rl_resp is not None:
        return rl_resp

    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None:
        return JsonResponse({"error": "Not a participant in this room."}, status=403)

    try:
        leave_waiting_room(game_session, participant)
    except LobbyError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse({"ok": True, "redirect_url": "/"})


@require_GET
def room_judge_link(request: HttpRequest, room_code: str) -> JsonResponse:
    """Return the spectator URL with judge_token (host only)."""
    session_key = _ensure_session_key(request)
    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None or game_session.host_session_key != session_key:
        return JsonResponse({"error": "Only the host can view the judge link."}, status=403)

    spectate_path = reverse("spectate_placeholder", kwargs={"room_code": game_session.room_code})
    return JsonResponse({"judge_url": f"{spectate_path}?token={game_session.judge_token}"})


@require_POST
def room_judge_link_rotate(request: HttpRequest, room_code: str) -> JsonResponse:
    """Rotate judge_token (host only) and revoke all open spectator sockets."""
    session_key = _ensure_session_key(request)
    rl_resp = _check_lobby_session_ratelimit(session_key)
    if rl_resp is not None:
        return rl_resp

    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None or game_session.host_session_key != session_key:
        return JsonResponse({"error": "Only the host can rotate the judge link."}, status=403)

    with transaction.atomic():
        locked = GameSession.objects.select_for_update().get(pk=game_session.pk)
        locked.judge_token = secrets.token_urlsafe(24)
        locked.save(update_fields=["judge_token"])
        transaction.on_commit(lambda: broadcast_judge_revoke(locked))

    spectate_path = reverse("spectate_placeholder", kwargs={"room_code": locked.room_code})
    return JsonResponse({"judge_url": f"{spectate_path}?token={locked.judge_token}"})


def _require_education_host(
    request: HttpRequest,
    room_code: str,
) -> tuple[GameSession | None, JsonResponse | None]:
    session_key = _ensure_session_key(request)
    game_session, participant = _get_session_and_participant(room_code, session_key)
    if game_session is None:
        return None, JsonResponse({"error": "Room not found."}, status=404)
    if participant is None or game_session.host_session_key != session_key:
        return None, JsonResponse({"error": "Only the host can manage quiz questions."}, status=403)
    is_edu = (
        game_session.mission_type == GameSession.MissionType.EDUCATION
        or (game_session.world_state or {}).get("mission", {}).get("type") == "education"
    )
    if not is_edu:
        return None, JsonResponse(
            {"error": "Quiz preview is only available in Education mode."}, status=400
        )
    if game_session.status != GameSession.Status.WAITING:
        return None, JsonResponse(
            {"error": "Cannot modify quiz after the game has started."}, status=409
        )
    return game_session, None


def _session_mission_topic_and_rounds(game_session: GameSession) -> tuple[str, int]:
    mission = (game_session.world_state or {}).get("mission") or {}
    topic = (
        str(game_session.topic_label or mission.get("topic") or "Networking").strip()
        or "Networking"
    )
    try:
        rounds = int(game_session.quiz_rounds or mission.get("rounds") or 5)
    except (TypeError, ValueError):
        rounds = 5
    return topic, rounds


def _get_or_init_preview_questions(game_session: GameSession) -> list[dict[str, Any]]:
    from apps.game.education_bank import generate_questions

    state = dict(game_session.initial_state or {})
    preview = state.get("quiz_preview")
    if isinstance(preview, list) and preview:
        return preview

    topic, rounds = _session_mission_topic_and_rounds(game_session)
    seed = int(game_session.seed or 1)
    generated = generate_questions(
        topic=topic,
        rounds=rounds,
        seed=seed,
        difficulty=game_session.difficulty,
    )
    state["quiz_preview"] = generated
    game_session.initial_state = state
    game_session.save(update_fields=["initial_state"])
    return generated


@require_GET
def room_quiz_preview(request: HttpRequest, room_code: str) -> JsonResponse:
    """Return host-only preview of Education quiz questions while waiting."""
    game_session, err = _require_education_host(request, room_code)
    if err is not None or game_session is None:
        return err or JsonResponse({"error": "Not found."}, status=404)

    topic, rounds = _session_mission_topic_and_rounds(game_session)
    questions = _get_or_init_preview_questions(game_session)
    has_unreviewed = any(not bool(q.get("reviewed", True)) for q in questions)
    return JsonResponse(
        {
            "room_code": game_session.room_code,
            "topic": topic,
            "rounds": rounds,
            "has_unreviewed": has_unreviewed,
            "notice": "AI-generated or unreviewed — double-check facts." if has_unreviewed else "",
            "questions": [
                {
                    "id": str(q.get("id", f"q-{i}")),
                    "stem": q.get("q") or q.get("stem", ""),
                    "source": q.get("source", "curated"),
                    "reviewed": bool(q.get("reviewed", True)),
                }
                for i, q in enumerate(questions)
            ],
        }
    )


@require_POST
def room_quiz_regenerate(request: HttpRequest, room_code: str) -> JsonResponse:
    """Regenerate Education quiz preview questions with a fresh seed (host only)."""
    from apps.game.education_bank import generate_questions

    session_key = _ensure_session_key(request)
    rl_resp = _check_lobby_session_ratelimit(session_key)
    if rl_resp is not None:
        return rl_resp

    game_session, err = _require_education_host(request, room_code)
    if err is not None or game_session is None:
        return err or JsonResponse({"error": "Not found."}, status=404)

    with transaction.atomic():
        locked = GameSession.objects.select_for_update().get(pk=game_session.pk)
        topic, rounds = _session_mission_topic_and_rounds(locked)
        new_seed = (int(locked.seed or 0) + 1) & 0x7FFFFFFF
        locked.seed = new_seed
        generated = generate_questions(
            topic=topic,
            rounds=rounds,
            seed=new_seed,
            difficulty=locked.difficulty,
        )
        state = dict(locked.initial_state or {})
        state["quiz_preview"] = generated
        locked.initial_state = state
        locked.save(update_fields=["seed", "initial_state"])

    return JsonResponse({"ok": True, "count": len(generated)})


@require_POST
def room_quiz_remove(request: HttpRequest, room_code: str, question_id: str) -> JsonResponse:
    """Remove a question by id from the host's Education quiz preview."""
    session_key = _ensure_session_key(request)
    rl_resp = _check_lobby_session_ratelimit(session_key)
    if rl_resp is not None:
        return rl_resp

    game_session, err = _require_education_host(request, room_code)
    if err is not None or game_session is None:
        return err or JsonResponse({"error": "Not found."}, status=404)

    with transaction.atomic():
        locked = GameSession.objects.select_for_update().get(pk=game_session.pk)
        questions = _get_or_init_preview_questions(locked)
        filtered = [q for q in questions if str(q.get("id", "")) != question_id]
        if len(filtered) == len(questions):
            return JsonResponse({"error": "Question not found."}, status=404)
        if len(filtered) < 1:
            return JsonResponse(
                {"error": "At least 1 question must remain."},
                status=400,
            )
        state = dict(locked.initial_state or {})
        state["quiz_preview"] = filtered
        locked.initial_state = state
        locked.save(update_fields=["initial_state"])

    return JsonResponse({"ok": True, "remaining": len(filtered)})
