"""HTTP security integration tests: CSP, headers, fixation, rate limits, /metrics, /ready, IDOR."""

import json

import pytest
from django.test import Client

from apps.game.models import GameSession
from apps.game.presence import get_redis_client, reset_redis_pools
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game
from apps.spectate.security import FAIL_KEY_PREFIX


def _clear_judge_fails() -> None:
    try:
        r = get_redis_client()
    except Exception:
        return
    try:
        keys = list(r.scan_iter(match=f"{FAIL_KEY_PREFIX}*"))
        if keys:
            r.delete(*keys)
    finally:
        r.close()


@pytest.mark.django_db
def test_prod_security_headers_and_csp_enforced(client: Client, settings) -> None:
    """T7/T11: Production security headers, CSP enforcement, and correlation IDs present."""
    settings.DEBUG = False
    settings.CSP_REPORT_ONLY = False

    resp = client.get("/")
    assert resp.status_code == 200
    assert "Content-Security-Policy" in resp
    assert "ws:" not in resp["Content-Security-Policy"]
    assert "wss:" in resp["Content-Security-Policy"]
    assert resp["X-Frame-Options"] == "DENY"
    assert resp["Referrer-Policy"] == "same-origin"
    assert resp["Cross-Origin-Resource-Policy"] == "same-origin"
    assert resp["Cross-Origin-Opener-Policy"] == "same-origin"
    assert "camera=()" in resp["Permissions-Policy"]
    assert "X-Request-ID" in resp
    assert "Server" not in resp
    assert resp.cookies["sessionid"]["httponly"]
    assert resp.cookies["sessionid"]["samesite"] == "Lax"


@pytest.mark.django_db
def test_csp_report_endpoint_limits_and_size(client: Client, settings, caplog) -> None:
    """T7/T11: /csp-report/ validates <=8KB JSON, redacts tokens, and enforces rate limits."""
    payload = {
        "csp-report": {
            "document-uri": "https://halftruth.example/spectate/ABC123/?token=SECRET",
            "violated-directive": "script-src",
            "blocked-uri": "https://evil.example/x.js?token=BAD",
        }
    }
    resp = client.post(
        "/csp-report/", data=json.dumps(payload), content_type="application/csp-report"
    )
    assert resp.status_code == 204
    assert "SECRET" not in caplog.text
    assert "BAD" not in caplog.text

    oversized = client.post("/csp-report/", data=("A" * 9000), content_type="application/json")
    assert oversized.status_code == 413

    settings.CSP_REPORT_LIMIT_PER_MIN = 2
    assert (
        client.post("/csp-report/", data="{}", content_type="application/json").status_code == 204
    )
    limited = client.post("/csp-report/", data="{}", content_type="application/json")
    assert limited.status_code == 429
    assert "Retry-After" in limited


@pytest.mark.django_db
def test_session_fixation_rotates_cookie_on_create_and_join() -> None:
    """T4: Pre-seeded session key rotates cleanly inside atomic room create and new join."""
    c_host = Client()
    c_host.get("/")
    pre_create_sk = c_host.session.session_key
    assert pre_create_sk

    create_resp = c_host.post(
        "/room/create/",
        {"nickname": "HostOne", "mode": "3P", "difficulty": "normal"},
    )
    assert create_resp.status_code == 302
    post_create_sk = c_host.session.session_key
    assert post_create_sk and post_create_sk != pre_create_sk
    room_code = create_resp["Location"].strip("/").split("/")[-1]
    session = GameSession.objects.get(room_code=room_code)
    assert session.host_session_key == post_create_sk

    c_joiner = Client()
    c_joiner.get("/")
    pre_join_sk = c_joiner.session.session_key
    assert pre_join_sk

    join_resp = c_joiner.post(
        "/room/join/",
        {"room_code": room_code, "nickname": "JoinTwo"},
    )
    assert join_resp.status_code == 302
    post_join_sk = c_joiner.session.session_key
    assert post_join_sk and post_join_sk != pre_join_sk


@pytest.mark.django_db
def test_http_rate_limits_create_join_and_lobby_actions(settings) -> None:
    """T4/T6: Create (>3 active/IP), unknown join (>8/10m), and lobby actions (>60/m) return 429."""
    settings.ROOM_CREATE_MAX_ACTIVE_PER_IP = 2
    settings.ROOM_CREATE_LIMIT_PER_HOUR = 5

    cli = Client()
    assert cli.post("/room/create/", {"nickname": "H1", "mode": "3P"}).status_code == 302
    r2 = cli.post("/room/create/", {"nickname": "H2", "mode": "3P"})
    assert r2.status_code == 302
    r3 = cli.post("/room/create/", {"nickname": "H3", "mode": "3P"})
    assert r3.status_code == 429
    assert "Retry-After" in r3

    room_code = r2["Location"].strip("/").split("/")[-1]

    settings.ROOM_JOIN_UNKNOWN_LIMIT_PER_10M = 2
    cli_anon = Client()
    assert cli_anon.post("/room/join/", {"room_code": "NOPE01", "nickname": "B"}).status_code == 400
    assert cli_anon.post("/room/join/", {"room_code": "NOPE02", "nickname": "B"}).status_code == 400
    limited_join = cli_anon.post("/room/join/", {"room_code": "NOPE03", "nickname": "B"})
    assert limited_join.status_code == 429
    assert "Retry-After" in limited_join

    settings.LOBBY_ACTION_LIMIT_PER_MIN = 2
    assert (
        cli.post(
            f"/room/{room_code}/role/",
            data=json.dumps({"action": "claim", "role": "hacker"}),
            content_type="application/json",
        ).status_code
        == 200
    )
    assert (
        cli.post(
            f"/room/{room_code}/ready/",
            data=json.dumps({"ready": True}),
            content_type="application/json",
        ).status_code
        == 200
    )
    limited_lobby = cli.post(
        f"/room/{room_code}/ready/",
        data=json.dumps({"ready": False}),
        content_type="application/json",
    )
    assert limited_lobby.status_code == 429
    assert "Retry-After" in limited_lobby


@pytest.mark.django_db
def test_metrics_endpoint_access_control(django_user_model, settings) -> None:
    """T12: /metrics returns 404 to anonymous/non-staff and 200 to staff or valid X-Metrics-Token."""
    settings.METRICS_AUTH_TOKEN = "metrics-secret-999"

    anon = Client()
    assert anon.get("/metrics").status_code == 404
    assert anon.get("/metrics", HTTP_X_METRICS_TOKEN="wrong").status_code == 404

    tok_ok = anon.get("/metrics", HTTP_X_METRICS_TOKEN="metrics-secret-999")
    assert tok_ok.status_code == 200
    assert b"halftruth_actions_total" in tok_ok.content

    normal_user = django_user_model.objects.create_user(username="u1", password="p1")
    c_u = Client()
    c_u.force_login(normal_user)
    assert c_u.get("/metrics").status_code == 404

    staff_user = django_user_model.objects.create_user(
        username="staff1", password="p1", is_staff=True
    )
    c_s = Client()
    c_s.force_login(staff_user)
    assert c_s.get("/metrics").status_code == 200


@pytest.mark.django_db
def test_ready_endpoint_checks_db_migrations_and_redis(client: Client, settings) -> None:
    """T10: /ready returns 200 when healthy and 503 when Redis is unreachable."""
    ok_resp = client.get("/ready")
    assert ok_resp.status_code == 200
    assert ok_resp.json()["status"] == "ready"
    assert ok_resp.json()["migrations"] == "ok"

    settings.REDIS_URL = "redis://127.0.0.1:6399/0"
    reset_redis_pools()
    try:
        bad_resp = client.get("/ready")
        assert bad_resp.status_code == 503
        assert bad_resp.json()["redis"] == "error"
    finally:
        reset_redis_pools()


@pytest.mark.django_db
def test_spectate_and_replay_idor_and_throttle(settings) -> None:
    """T4/T5: Strangers receive 404; repeated wrong tokens trigger 429 throttle."""
    _clear_judge_fails()
    settings.JUDGE_FAILED_ATTEMPTS_LIMIT = 3
    try:
        session, p1 = create_room("h1", "Alice", mode="3P")
        _, p2 = join_room(session.room_code, "p2", "Bob")
        _, p3 = join_room(session.room_code, "p3", "Carol")
        claim_role(session, p1, "hacker")
        claim_role(session, p2, "analyst")
        claim_role(session, p3, "agent")
        set_ready(session, p1, True)
        set_ready(session, p2, True)
        set_ready(session, p3, True)
        start_game(session, "h1")

        stranger = Client()
        assert stranger.get(f"/replay/{session.room_code}/").status_code == 404
        assert stranger.get(f"/spectate/{session.room_code}/?token=bad1").status_code == 404
        assert stranger.get(f"/spectate/{session.room_code}/?token=bad2").status_code == 404
        throttled = stranger.get(f"/spectate/{session.room_code}/?token=bad3")
        assert throttled.status_code == 429
    finally:
        _clear_judge_fails()
