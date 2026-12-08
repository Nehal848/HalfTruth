"""Game views for the Phase 4 play UI and DEBUG-only Phase 3 debug console."""

import json

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.game import projector
from apps.game.models import GameSession, PlayerParticipant
from apps.game.pipeline import ActionError, process_action
from apps.game.presence import build_players_presence
from apps.game.puzzles import registry
from apps.game.services import end_game, leave_active_session, remaining_ms, settle_if_expired
from apps.lobby.services import LobbyError, NotHost, close_waiting_room, leave_waiting_room

ALLOWED_ROLES = ("hacker", "analyst", "agent", "coordinator")


def _load_authorized_participant(
    request: HttpRequest,
    room_code: str,
) -> tuple[GameSession | None, PlayerParticipant | None]:
    session_key = request.session.session_key
    normalized = room_code.strip().upper()
    try:
        game_session = GameSession.objects.get(room_code=normalized)
    except GameSession.DoesNotExist:
        return None, None

    if not session_key:
        return game_session, None

    participant = PlayerParticipant.objects.filter(
        session=game_session,
        session_key=session_key,
    ).first()
    return game_session, participant


@require_GET
def play_view(request: HttpRequest, room_code: str) -> HttpResponse:
    """Render the Phase 4 playable role interface (includes ONLY the player's role partial)."""
    game_session, participant = _load_authorized_participant(request, room_code)
    if game_session is None:
        return redirect("landing")
    if participant is None or not participant.role or participant.role not in ALLOWED_ROLES:
        return redirect("room_lobby", room_code=game_session.room_code)
    if game_session.status == GameSession.Status.WAITING:
        return redirect("room_lobby", room_code=game_session.room_code)

    game_session = settle_if_expired(game_session)

    role = participant.role
    now = timezone.now()
    duration_ms = projector.compute_duration_ms(
        game_session.mode,
        game_session.difficulty,
        game_session.started_at,
        game_session.expires_at,
    )
    if game_session.status in (GameSession.Status.WON, GameSession.Status.LOST):
        rem_ms = (
            remaining_ms(game_session, now=game_session.ended_at)
            if game_session.ended_at is not None
            else 0
        )
    else:
        rem_ms = remaining_ms(game_session, now=now)

    projection = projector.project(
        game_session.world_state,
        role,
        version=game_session.version,
        status=game_session.status,
        duration_ms=duration_ms,
        started_at=game_session.started_at,
        now=now,
    )
    players = build_players_presence(game_session, now=now)

    end_reason = None
    if game_session.status in (GameSession.Status.WON, GameSession.Status.LOST):
        end_event = game_session.events.filter(action_type="game_ended").order_by("-seq").first()
        if end_event is not None:
            end_reason = end_event.result.get("reason") or end_event.payload.get("reason")

    bootstrap = {
        "roomCode": game_session.room_code,
        "participantId": participant.id,
        "role": role,
        "isHost": participant.session_key == game_session.host_session_key,
        "debug": settings.DEBUG,
        "initialState": projection,
        "initialPlayers": players,
        "remainingMs": rem_ms,
        "durationMs": duration_ms,
        "endReason": end_reason,
        "iceServers": getattr(settings, "WEBRTC_ICE_SERVERS", []),
    }

    return render(
        request,
        "game/play.html",
        {
            "game_session": game_session,
            "participant": participant,
            "role": role,
            "role_template": f"game/roles/{role}.html",
            "bootstrap": bootstrap,
        },
    )


@require_http_methods(["GET", "POST"])
def play_debug(request: HttpRequest, room_code: str) -> HttpResponse:
    """Render the Phase 3 debug console (available only when settings.DEBUG is True)."""
    if not settings.DEBUG:
        raise Http404("Debug console is only available when DEBUG=True.")

    game_session, participant = _load_authorized_participant(request, room_code)
    if game_session is None:
        return redirect("landing")
    if participant is None:
        return redirect("room_lobby", room_code=game_session.room_code)
    if game_session.status == GameSession.Status.WAITING:
        return redirect("room_lobby", room_code=game_session.room_code)

    game_session = settle_if_expired(game_session)

    action_error = ""
    action_feedback = ""

    if request.method == "POST":
        action_name = request.POST.get("action", "").strip()
        raw_payload = request.POST.get("payload", "{}").strip() or "{}"
        try:
            payload = json.loads(raw_payload)
            if not isinstance(payload, dict):
                raise ValueError("Payload must be a JSON object.")
            result = process_action(
                game_session.id,
                participant.id,
                action_name,
                payload,
            )
            action_feedback = json.dumps(result.feedback)
            game_session.refresh_from_db()
        except (ValueError, json.JSONDecodeError) as exc:
            action_error = f"Invalid JSON payload: {exc}"
        except ActionError as exc:
            action_error = f"{exc.code}: {exc.message}"

    role = participant.role or ""
    duration_ms = projector.compute_duration_ms(
        game_session.mode,
        game_session.difficulty,
        game_session.started_at,
        game_session.expires_at,
    )
    projection = projector.project(
        game_session.world_state,
        role,
        version=game_session.version,
        status=game_session.status,
        duration_ms=duration_ms,
        started_at=game_session.started_at,
    )
    allowed_actions = registry.actions_for_role(role)

    return render(
        request,
        "game/play_placeholder.html",
        {
            "game_session": game_session,
            "participant": participant,
            "projection": projection,
            "private_json": json.dumps(projection["private"], indent=2),
            "puzzles_json": json.dumps(projection["puzzles"], indent=2),
            "allowed_actions": allowed_actions,
            "action_error": action_error,
            "action_feedback": action_feedback,
        },
    )


@require_POST
def play_end_session(request: HttpRequest, room_code: str) -> JsonResponse:
    """End an active (or waiting) session immediately (host only)."""
    game_session, participant = _load_authorized_participant(request, room_code)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None or game_session.host_session_key != request.session.session_key:
        return JsonResponse({"error": "Only the host can end the session."}, status=403)

    if game_session.status == GameSession.Status.WAITING:
        try:
            close_waiting_room(game_session, request.session.session_key or "")
        except NotHost as exc:
            return JsonResponse({"error": str(exc)}, status=403)
        except LobbyError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
    elif game_session.status == GameSession.Status.ACTIVE:
        end_game(
            game_session.id,
            str(GameSession.Status.LOST),
            "host_ended",
            broadcast=True,
        )

    return JsonResponse({"ok": True, "status": "LOST", "reason": "host_ended"})


@require_POST
def play_leave_session(request: HttpRequest, room_code: str) -> JsonResponse:
    """Allow a non-host participant to leave an active, waiting, or finished session."""
    game_session, participant = _load_authorized_participant(request, room_code)
    if game_session is None:
        return JsonResponse({"error": "Room not found."}, status=404)
    if participant is None:
        return JsonResponse({"error": "Not a participant in this room."}, status=403)
    if game_session.host_session_key == request.session.session_key:
        return JsonResponse({"error": "Host must use End Session instead of Leave."}, status=400)

    if game_session.status == GameSession.Status.WAITING:
        try:
            leave_waiting_room(game_session, participant)
        except LobbyError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
    else:
        try:
            leave_active_session(game_session.id, participant.id)
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse({"ok": True, "redirect_url": "/"})
