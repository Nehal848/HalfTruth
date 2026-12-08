"""View tests for Phase 1 lobby, access control, CSRF, and placeholders."""

import json

import pytest
from django.test import Client

from apps.game.models import GameSession


@pytest.mark.django_db
def test_create_join_and_lobby_access_control() -> None:
    """Host creates room, stranger is redirected from lobby, joiner enters lobby."""
    host_client = Client()
    resp = host_client.post(
        "/room/create/",
        {"nickname": "Alice", "mode": "3P", "difficulty": "normal"},
    )
    assert resp.status_code == 302
    lobby_url = resp["Location"]
    room_code = lobby_url.strip("/").split("/")[-1]

    # Stranger without participant record is redirected to landing with ?code=
    stranger_client = Client()
    stranger_resp = stranger_client.get(lobby_url)
    assert stranger_resp.status_code == 302
    assert f"code={room_code}" in stranger_resp["Location"]

    # Joiner posts to /room/join/
    join_resp = stranger_client.post(
        "/room/join/",
        {"room_code": room_code.lower(), "nickname": "Bob"},
    )
    assert join_resp.status_code == 302
    assert join_resp["Location"] == lobby_url

    # Lobby renders without leaking secrets
    session = GameSession.objects.get(room_code=room_code)
    lobby_page = host_client.get(lobby_url)
    assert lobby_page.status_code == 200
    html = lobby_page.content.decode("utf-8")
    assert session.judge_token not in html
    assert str(session.seed) not in html
    assert "world_state" not in html


@pytest.mark.django_db
def test_csrf_enforced_on_post_endpoints() -> None:
    """POST endpoints reject requests lacking a CSRF token."""
    csrf_client = Client(enforce_csrf_checks=True)
    resp = csrf_client.post(
        "/room/create/",
        {"nickname": "Alice", "mode": "3P", "difficulty": "normal"},
    )
    assert resp.status_code == 403


@pytest.mark.django_db
def test_role_ready_start_and_judge_link_flow() -> None:
    """Test full 3P HTTP flow, host-only guards, and spectator token check."""
    c1, c2, c3 = Client(), Client(), Client()

    r1 = c1.post("/room/create/", {"nickname": "Alice", "mode": "3P", "difficulty": "normal"})
    room_code = r1["Location"].strip("/").split("/")[-1]
    c2.post("/room/join/", {"room_code": room_code, "nickname": "Bob"})
    c3.post("/room/join/", {"room_code": room_code, "nickname": "Carol"})

    # Claim roles
    assert (
        c1.post(
            f"/room/{room_code}/role/",
            data=json.dumps({"action": "claim", "role": "hacker"}),
            content_type="application/json",
        ).status_code
        == 200
    )
    assert (
        c2.post(
            f"/room/{room_code}/role/",
            data=json.dumps({"action": "claim", "role": "analyst"}),
            content_type="application/json",
        ).status_code
        == 200
    )
    assert (
        c3.post(
            f"/room/{room_code}/role/",
            data=json.dumps({"action": "claim", "role": "agent"}),
            content_type="application/json",
        ).status_code
        == 200
    )

    # Ready up
    for client in (c1, c2, c3):
        assert (
            client.post(
                f"/room/{room_code}/ready/",
                data=json.dumps({"ready": True}),
                content_type="application/json",
            ).status_code
            == 200
        )

    # Non-host cannot get judge link or start
    assert c2.get(f"/room/{room_code}/judge-link/").status_code == 403
    assert c2.post(f"/room/{room_code}/start/").status_code == 403

    # Host gets judge link & validates spectator stub
    judge_resp = c1.get(f"/room/{room_code}/judge-link/")
    assert judge_resp.status_code == 200
    judge_url = judge_resp.json()["judge_url"]

    assert Client().get(f"/spectate/{room_code}/?token=wrong-token").status_code == 404
    assert Client().get(judge_url).status_code == 200

    # Host starts game
    snap_before = c2.get(f"/room/{room_code}/snapshot/")
    assert snap_before.status_code == 200
    assert snap_before.json()["can_start"] is True

    start_resp = c1.post(f"/room/{room_code}/start/")
    assert start_resp.status_code == 200
    play_url = start_resp.json()["play_url"]
    assert play_url == f"/play/{room_code}/"

    snap_after = c2.get(f"/room/{room_code}/snapshot/")
    assert snap_after.status_code == 200
    assert snap_after.json()["play_url"] == play_url

    # Lobby now redirects participants to /play/<code>/
    assert c2.get(f"/room/{room_code}/")["Location"] == play_url

    # Play placeholder renders without secrets
    session = GameSession.objects.get(room_code=room_code)
    play_page = c2.get(play_url)
    assert play_page.status_code == 200
    play_html = play_page.content.decode("utf-8")
    assert "analyst" in play_html.lower()
    assert session.judge_token not in play_html
    assert str(session.seed) not in play_html


@pytest.mark.django_db
def test_dev_echo_and_error_forms_render() -> None:
    """Verify /dev/echo/ renders and invalid create/join submissions show errors."""
    client = Client()
    assert client.get("/dev/echo/").status_code == 200

    bad_create = client.post("/room/create/", {"nickname": "   ", "mode": "3P"})
    assert bad_create.status_code == 400

    bad_join = client.post("/room/join/", {"room_code": "ZZZZZZ", "nickname": "Bob"})
    assert bad_join.status_code == 400


@pytest.mark.django_db
def test_how_to_play_and_landing_return_card() -> None:
    """Verify /how-to-play/ renders and landing shows active membership card."""
    c1 = Client()
    htp = c1.get("/how-to-play/")
    assert htp.status_code == 200
    assert "How to Play HalfTruth" in htp.content.decode("utf-8")

    resp = c1.post("/room/create/", {"nickname": "Host", "mode": "3P", "difficulty": "normal"})
    assert resp.status_code == 302
    room_code = resp["Location"].strip("/").split("/")[-1]

    landing_resp = c1.get("/")
    assert landing_resp.status_code == 200
    html = landing_resp.content.decode("utf-8")
    assert "Return to Your Room" in html
    assert room_code in html


@pytest.mark.django_db
def test_host_kick_mode_switch_and_room_blocked() -> None:
    """Verify host kick, mode switch, and room_blocked page for full/active rooms."""
    c1, c2 = Client(), Client()
    resp = c1.post("/room/create/", {"nickname": "Alice", "mode": "4P", "difficulty": "normal"})
    room_code = resp["Location"].strip("/").split("/")[-1]
    c2.post("/room/join/", {"room_code": room_code, "nickname": "Bob"})

    # Bob claims coordinator in 4P
    c2.post(f"/room/{room_code}/role/", {"action": "claim", "role": "coordinator"})
    bob_id = GameSession.objects.get(room_code=room_code).participants.get(nickname="Bob").id

    # Non-host cannot switch mode or kick
    assert c2.post(f"/room/{room_code}/mode/", {"mode": "3P"}).status_code == 403
    assert c2.post(f"/room/{room_code}/kick/", {"participant_id": bob_id}).status_code == 403

    # Host switches 4P -> 3P: coordinator role released
    mode_resp = c1.post(f"/room/{room_code}/mode/", {"mode": "3P"})
    assert mode_resp.status_code == 200
    assert mode_resp.json()["snapshot"]["mode"] == "3P"
    assert (
        GameSession.objects.get(room_code=room_code).participants.get(nickname="Bob").role is None
    )

    # Host kicks Bob
    kick_resp = c1.post(f"/room/{room_code}/kick/", {"participant_id": bob_id})
    assert kick_resp.status_code == 200
    assert len(kick_resp.json()["snapshot"]["participants"]) == 1

    # Fill 3P room and verify outsider sees room_blocked (409)
    c3, c4, outsider = Client(), Client(), Client()
    c3.post("/room/join/", {"room_code": room_code, "nickname": "Carol"})
    c4.post("/room/join/", {"room_code": room_code, "nickname": "Dave"})
    blocked_full = outsider.get(f"/room/{room_code}/")
    assert blocked_full.status_code == 409
    assert "full" in blocked_full.content.decode("utf-8").lower()

    # Mark active and verify outsider sees room_blocked (403)
    session = GameSession.objects.get(room_code=room_code)
    session.status = GameSession.Status.ACTIVE
    session.save(update_fields=["status"])
    blocked_active = outsider.get(f"/room/{room_code}/")
    assert blocked_active.status_code == 403
    assert "in progress" in blocked_active.content.decode("utf-8").lower()


@pytest.mark.django_db
def test_separate_public_pages_and_deferred_step_scripts() -> None:
    """Verify separated pages render with unified HUD nav, back controls, and deferred scripts."""
    client = Client()

    landing_html = client.get("/").content.decode("utf-8")
    assert 'href="/how-to-play/"' in landing_html
    assert 'href="/mission/"' in landing_html
    assert 'id="px-landing-nav" class="px-hud-nav-wrap ht-nav-splash-hidden"' in landing_html
    seat_html = client.get("/?seat=1").content.decode("utf-8")
    assert 'id="px-landing-nav" class="px-hud-nav-wrap"' in seat_html
    assert 'id="role-hacker"' in landing_html
    assert 'id="role-analyst"' in landing_html
    assert 'id="role-agent"' in landing_html
    assert 'id="role-coordinator"' in landing_html
    assert 'id="role-inspection"' in landing_html
    assert 'id="px-landing-back"' not in landing_html
    for shape_cls in (
        "px-shape-hacker",
        "px-shape-analyst",
        "px-shape-agent",
        "px-shape-coordinator",
    ):
        assert shape_cls in landing_html
    assert landing_html.index("step_nav.js") < landing_html.index("three.min.js")
    assert landing_html.index("three.min.js") < landing_html.index("landing.js")
    assert landing_html.index("landing.js") < landing_html.index("alpine.min.js")

    roles_html = client.get("/roles/?role=analyst").content.decode("utf-8")
    assert "Four Distinct" in roles_html
    for shape_cls in (
        "px-shape-hacker",
        "px-shape-analyst",
        "px-shape-agent",
        "px-shape-coordinator",
    ):
        assert shape_cls in roles_html
    assert 'id="roles-back-btn"' in roles_html

    practice_html = client.get("/practice/").content.decode("utf-8")
    assert "15-SECOND SOLO DEFUSAL" in practice_html
    assert 'id="practice-back-btn"' in practice_html

    mission_html = client.get("/mission/").content.decode("utf-8")
    assert 'id="mission-back-btn"' in mission_html
    assert "<script defer" in mission_html
    assert "mission.js" in mission_html

    session_html = client.get("/session/").content.decode("utf-8")
    assert 'id="session-back-btn"' in session_html
    assert "<script defer" in session_html
    assert "session_entry.js" in session_html


@pytest.mark.django_db
def test_share_link_does_not_auto_join_or_fill_room() -> None:
    """GET /?code= share links must not occupy seats on preview/prefetch before POST join."""
    host = Client()
    create_resp = host.post(
        "/room/create/",
        {"nickname": "Alice", "mode": "3P", "difficulty": "normal"},
    )
    assert create_resp.status_code == 302
    lobby_url = create_resp["Location"]
    room_code = lobby_url.strip("/").split("/")[-1]
    session = GameSession.objects.get(room_code=room_code)
    assert session.participants.count() == 1

    # Link preview bots / different browsers opening GET /?code= must NOT steal seats
    for _ in range(5):
        preview_client = Client()
        resp = preview_client.get(f"/?code={room_code}")
        assert resp.status_code == 302
        assert resp["Location"] == f"/session/?code={room_code}"
    assert session.participants.count() == 1

    # Host opening the share link still returns straight to their lobby
    host_reopen = host.get(f"/?code={room_code}")
    assert host_reopen.status_code == 302
    assert host_reopen["Location"] == lobby_url

    # Two real players on other devices join via POST /room/join/
    c2, c3, c4 = Client(), Client(), Client()
    assert c2.post("/room/join/", {"room_code": room_code, "nickname": "Bob"}).status_code == 302
    assert c3.post("/room/join/", {"room_code": room_code, "nickname": "Carol"}).status_code == 302
    assert session.participants.count() == 3

    # A 4th device opening the share link sees the 409 full-room page
    blocked_share = c4.get(f"/?code={room_code}")
    assert blocked_share.status_code == 409
    assert "full" in blocked_share.content.decode("utf-8").lower()
