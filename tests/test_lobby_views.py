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
