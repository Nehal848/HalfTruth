"""Spectator / Judge HTTP views and staff room hub."""

import secrets

from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from apps.game.metrics import collect_metrics_snapshot
from apps.game.models import GameSession
from apps.game.services import remaining_ms
from apps.spectate.security import (
    client_ip_from_request,
    is_judge_throttled,
    record_judge_failure,
)


def _apply_security_headers(response: HttpResponse) -> HttpResponse:
    response["Referrer-Policy"] = "no-referrer"
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = "noindex"
    return response


def _validate_token_access(
    request: HttpRequest,
    room_code: str,
    *,
    allow_session_fallback: bool,
) -> tuple[GameSession | None, HttpResponse | None]:
    ip = client_ip_from_request(request)
    if is_judge_throttled(ip):
        return None, _apply_security_headers(HttpResponse("Too many failed attempts.", status=429))

    normalized = room_code.strip().upper()
    query_token = request.GET.get("token", "")
    session_tokens = request.session.get("judge_tokens") or {}
    stored_token = session_tokens.get(normalized, "") if allow_session_fallback else ""
    candidate = query_token or stored_token

    try:
        game_session = GameSession.objects.get(room_code=normalized)
    except GameSession.DoesNotExist:
        record_judge_failure(ip)
        return None, _apply_security_headers(HttpResponse("Not found.", status=404))

    if not candidate or not secrets.compare_digest(candidate, game_session.judge_token):
        if normalized in session_tokens:
            session_tokens.pop(normalized, None)
            request.session["judge_tokens"] = session_tokens
        record_judge_failure(ip)
        if is_judge_throttled(ip):
            return None, _apply_security_headers(
                HttpResponse("Too many failed attempts.", status=429)
            )
        return None, _apply_security_headers(HttpResponse("Not found.", status=404))

    return game_session, None


@require_GET
def spectate_dashboard(request: HttpRequest, room_code: str) -> HttpResponse:
    """Validate judge_token and render the read-only Judge / Spectator dashboard."""
    game_session, err_resp = _validate_token_access(
        request,
        room_code,
        allow_session_fallback=True,
    )
    if err_resp is not None or game_session is None:
        return err_resp or _apply_security_headers(HttpResponse("Not found.", status=404))

    # Persist validated token in Django session so same-tab reload works after replaceState
    session_tokens = dict(request.session.get("judge_tokens") or {})
    session_tokens[game_session.room_code] = game_session.judge_token
    request.session["judge_tokens"] = session_tokens

    bootstrap = {
        "roomCode": game_session.room_code,
        "token": game_session.judge_token,
        "mode": game_session.mode,
        "difficulty": game_session.difficulty,
        "initialStatus": game_session.status,
    }
    response = render(
        request,
        "spectate/dashboard.html",
        {
            "game_session": game_session,
            "bootstrap": bootstrap,
        },
    )
    return _apply_security_headers(response)


@require_GET
def spectate_metrics_json(request: HttpRequest, room_code: str) -> HttpResponse:
    """Return a single live server-side metrics snapshot (requires valid ?token=)."""
    game_session, err_resp = _validate_token_access(
        request,
        room_code,
        allow_session_fallback=False,
    )
    if err_resp is not None or game_session is None:
        return err_resp or _apply_security_headers(HttpResponse("Not found.", status=404))

    payload = collect_metrics_snapshot(game_session)
    return _apply_security_headers(JsonResponse(payload))


@require_GET
def judge_hub(request: HttpRequest) -> HttpResponse:
    """Staff-only room directory with spectate & finished replay links; 404 for non-staff."""
    if not request.user.is_authenticated or not request.user.is_staff:
        raise Http404("Not found.")

    now = timezone.now()
    sessions = (
        GameSession.objects.filter(
            status__in=[GameSession.Status.WAITING, GameSession.Status.ACTIVE]
        )
        .prefetch_related("participants")
        .order_by("-created_at")
    )

    rows = []
    for s in sessions:
        rows.append(
            {
                "room_code": s.room_code,
                "mode": s.mode,
                "difficulty": s.difficulty,
                "status": s.status,
                "player_count": s.participants.count(),
                "remaining_ms": (
                    remaining_ms(s, now=now) if s.status == GameSession.Status.ACTIVE else None
                ),
                "spectate_url": f"/spectate/{s.room_code}/?token={s.judge_token}",
            }
        )

    finished_sessions = (
        GameSession.objects.filter(status__in=[GameSession.Status.WON, GameSession.Status.LOST])
        .prefetch_related("participants")
        .order_by("-ended_at", "-created_at")[:50]
    )
    finished_rows = [
        {
            "room_code": s.room_code,
            "mode": s.mode,
            "difficulty": s.difficulty,
            "status": s.status,
            "player_count": s.participants.count(),
            "ended_at": s.ended_at,
            "replay_url": f"/replay/{s.room_code}/",
        }
        for s in finished_sessions
    ]

    response = render(
        request,
        "spectate/hub.html",
        {"rooms": rows, "finished_rooms": finished_rows},
    )
    return _apply_security_headers(response)
