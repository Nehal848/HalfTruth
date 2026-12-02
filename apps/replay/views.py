"""HTTP endpoints for forensic game replay, JSON bundle, frame state, and export."""

import json

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.replay.services import (
    ReplayNotAvailable,
    ReplayTooLarge,
    authorize_replay_request,
    build_export_payload,
    get_replay_bundle,
    get_replay_frame_payload,
    is_replay_rate_limited,
)


def _apply_no_store_headers(response: HttpResponse) -> HttpResponse:
    response["Referrer-Policy"] = "no-referrer"
    response["Cache-Control"] = "no-store"
    response["X-Robots-Tag"] = "noindex"
    return response


def _apply_private_cache_headers(response: HttpResponse, etag: str | None = None) -> HttpResponse:
    response["Referrer-Policy"] = "no-referrer"
    response["Cache-Control"] = "private, no-cache"
    response["X-Robots-Tag"] = "noindex"
    if etag:
        response["ETag"] = etag
    return response


def _etag_matches(header_val: str | None, target_etag: str) -> bool:
    if not header_val:
        return False
    clean_target = target_etag.strip().removeprefix("W/").strip('"')
    for part in header_val.split(","):
        etag_item = part.strip()
        if etag_item == "*":
            return True
        if etag_item.removeprefix("W/").strip('"') == clean_target:
            return True
    return False


def _render_error(
    request: HttpRequest,
    *,
    status_code: int,
    title: str,
    message: str,
    room_code: str = "",
) -> HttpResponse:
    response = render(
        request,
        "replay/error.html",
        {
            "status_code": status_code,
            "error_title": title,
            "error_message": message,
            "room_code": room_code,
        },
        status=status_code,
    )
    return _apply_no_store_headers(response)


@require_GET
def replay_view(request: HttpRequest, room_code: str) -> HttpResponse:
    """Render the replay viewer HTML shell only (zero game secrets or payload embedded)."""
    normalized = room_code.strip().upper()
    session, err_status, err_msg = authorize_replay_request(request, normalized)
    if err_status == 429:
        return _render_error(
            request,
            status_code=429,
            title="Too Many Attempts",
            message=err_msg,
        )
    if err_status == 404:
        return _render_error(
            request,
            status_code=404,
            title="Replay Not Found",
            message="The requested replay could not be found or you do not have access.",
        )
    if err_status == 409 or session is None:
        return _render_error(
            request,
            status_code=409,
            title="Replay Unavailable Yet",
            message=err_msg or "Replay opens when the game ends.",
            room_code=normalized,
        )

    max_frames = int(getattr(settings, "REPLAY_MAX_FRAMES", 2000))
    if session.events.count() > max_frames:
        return _render_error(
            request,
            status_code=413,
            title="Replay Too Large",
            message=f"Session exceeds the maximum replay limit of {max_frames} frames.",
            room_code=session.room_code,
        )

    bootstrap = {
        "roomCode": session.room_code,
        "dataUrl": f"/replay/{session.room_code}/data.json",
        "frameUrlTemplate": f"/replay/{session.room_code}/frame/{{i}}.json",
        "exportUrl": f"/replay/{session.room_code}/export.json",
    }
    response = render(
        request,
        "replay/view.html",
        {
            "room_code": session.room_code,
            "bootstrap": bootstrap,
        },
    )
    return _apply_no_store_headers(response)


@require_GET
def replay_data_json(request: HttpRequest, room_code: str) -> HttpResponse:
    """Return the full cached replay bundle JSON with ETag and conditional 304 support."""
    session, err_status, err_msg = authorize_replay_request(request, room_code)
    if err_status != 200 or session is None:
        return _apply_no_store_headers(JsonResponse({"error": err_msg}, status=err_status))
    if is_replay_rate_limited(request):
        return _apply_no_store_headers(
            JsonResponse({"error": "Replay rate limit exceeded."}, status=429)
        )

    try:
        bundle = get_replay_bundle(session)
    except ReplayNotAvailable as exc:
        return _apply_no_store_headers(JsonResponse({"error": str(exc)}, status=409))
    except ReplayTooLarge as exc:
        return _apply_no_store_headers(JsonResponse({"error": str(exc)}, status=413))

    head_hash = bundle["integrity"]["head_hash"]
    etag = f'"{head_hash}"'
    if _etag_matches(request.META.get("HTTP_IF_NONE_MATCH"), etag):
        return _apply_private_cache_headers(HttpResponse(status=304), etag=etag)

    return _apply_private_cache_headers(JsonResponse(bundle), etag=etag)


@require_GET
def replay_frame_json(request: HttpRequest, room_code: str, frame_index: int) -> HttpResponse:
    """Return full authoritative world_state (with secrets) at frame `frame_index` for God View."""
    session, err_status, err_msg = authorize_replay_request(request, room_code)
    if err_status != 200 or session is None:
        return _apply_no_store_headers(JsonResponse({"error": err_msg}, status=err_status))
    if is_replay_rate_limited(request):
        return _apply_no_store_headers(
            JsonResponse({"error": "Replay rate limit exceeded."}, status=429)
        )

    try:
        payload = get_replay_frame_payload(session, frame_index)
    except ReplayNotAvailable as exc:
        return _apply_no_store_headers(JsonResponse({"error": str(exc)}, status=409))
    except ReplayTooLarge as exc:
        return _apply_no_store_headers(JsonResponse({"error": str(exc)}, status=413))
    except IndexError:
        return _apply_no_store_headers(
            JsonResponse({"error": "Frame index out of range."}, status=404)
        )

    return _apply_private_cache_headers(JsonResponse(payload))


@require_GET
def replay_export_json(request: HttpRequest, room_code: str) -> HttpResponse:
    """Return downloadable self-sufficient forensic archive JSON for `room_code`."""
    session, err_status, err_msg = authorize_replay_request(request, room_code)
    if err_status != 200 or session is None:
        return _apply_no_store_headers(JsonResponse({"error": err_msg}, status=err_status))
    if is_replay_rate_limited(request):
        return _apply_no_store_headers(
            JsonResponse({"error": "Replay rate limit exceeded."}, status=429)
        )

    try:
        payload = build_export_payload(session)
    except ReplayNotAvailable as exc:
        return _apply_no_store_headers(JsonResponse({"error": str(exc)}, status=409))
    except ReplayTooLarge as exc:
        return _apply_no_store_headers(JsonResponse({"error": str(exc)}, status=413))

    response = HttpResponse(
        json.dumps(payload, indent=2),
        content_type="application/json",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="halftruth-replay-{session.room_code}.json"'
    )
    return _apply_no_store_headers(response)
