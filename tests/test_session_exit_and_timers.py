"""Tests for host End Session, non-host Leave controls, and 12-minute timers across modes."""

import io
import json

import pytest
from django.core.management import call_command
from django.test import Client

from apps.game.models import GameSession, PlayerParticipant
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game


def _create_full_room(*, mode: str = "3P", difficulty: str = "normal", mission: dict | None = None):
    c_host = Client()
    c_host.get("/")
    sess, p_host = create_room(
        c_host.session.session_key,
        "HostOps",
        mode=mode,
        difficulty=difficulty,
        mission=mission,
    )
    claim_role(sess, p_host, "hacker")
    set_ready(sess, p_host, True)

    clients = {"host": c_host}
    parts = {"host": p_host}
    other_roles = ["analyst", "agent"] + (["coordinator"] if mode == "4P" else [])
    for role in other_roles:
        cl = Client()
        cl.get("/")
        _, p = join_room(sess.room_code, cl.session.session_key, f"P-{role}")
        claim_role(sess, p, role)
        set_ready(sess, p, True)
        clients[role] = cl
        parts[role] = p
    return sess, parts, clients


@pytest.mark.django_db
@pytest.mark.parametrize("mode", ["3P", "4P"])
@pytest.mark.parametrize("difficulty", ["easy", "normal", "hard"])
@pytest.mark.parametrize(
    "mission",
    [
        {"type": "classic"},
        {"type": "system_rescue", "subject": "networking", "rounds": 3},
    ],
)
def test_12_minute_timer_applies_to_both_classic_and_system_rescue(
    mode: str,
    difficulty: str,
    mission: dict,
) -> None:
    """Both Classic and System Rescue use a 720-second (12 min) timer across modes & difficulties."""
    sess, _, clients = _create_full_room(mode=mode, difficulty=difficulty, mission=mission)
    started = start_game(sess, clients["host"].session.session_key)
    assert started.started_at is not None
    assert started.expires_at is not None
    assert int((started.expires_at - started.started_at).total_seconds()) == 720


@pytest.mark.django_db
def test_waiting_lobby_host_end_and_non_host_leave() -> None:
    """Host can end a waiting lobby (non-hosts get 403); non-hosts can leave (host gets 400)."""
    sess, _, clients = _create_full_room(
        mode="3P", difficulty="normal", mission={"type": "classic"}
    )

    # Non-host cannot end session
    resp_forbidden = clients["analyst"].post(f"/room/{sess.room_code}/end/")
    assert resp_forbidden.status_code == 403

    # Host cannot leave (must end session)
    resp_host_leave = clients["host"].post(f"/room/{sess.room_code}/leave/")
    assert resp_host_leave.status_code == 400

    # Non-host leaves lobby cleanly
    resp_leave = clients["analyst"].post(f"/room/{sess.room_code}/leave/")
    assert resp_leave.status_code == 200
    assert resp_leave.json()["redirect_url"] == "/"
    assert PlayerParticipant.objects.filter(session=sess).count() == 2

    # Host ends waiting lobby for everyone
    resp_end = clients["host"].post(f"/room/{sess.room_code}/end/")
    assert resp_end.status_code == 200
    sess.refresh_from_db()
    assert sess.status == GameSession.Status.LOST
    assert sess.end_reason == "host_ended"


@pytest.mark.django_db
def test_active_play_host_end_session_and_non_host_leave_with_replay() -> None:
    """In active play, non-host can leave cleanly and host can end session at any time."""
    sess, parts, clients = _create_full_room(
        mode="3P",
        difficulty="normal",
        mission={"type": "system_rescue", "subject": "networking", "rounds": 3},
    )
    sess = start_game(sess, clients["host"].session.session_key)

    # Play page exposes isHost in bootstrap & renders host End vs non-host Leave button
    host_play = clients["host"].get(f"/play/{sess.room_code}/").content.decode("utf-8")
    agent_play = clients["agent"].get(f"/play/{sess.room_code}/").content.decode("utf-8")
    assert "ht-end-session-btn" in host_play
    assert "ht-leave-session-btn" in agent_play

    # Non-host cannot end active session
    assert clients["agent"].post(f"/play/{sess.room_code}/end/").status_code == 403

    # Host cannot leave active session
    assert clients["host"].post(f"/play/{sess.room_code}/leave/").status_code == 400

    # Non-host leaves active session -> landing no longer forces active membership resume
    leave_resp = clients["analyst"].post(f"/play/{sess.room_code}/leave/")
    assert leave_resp.status_code == 200
    assert leave_resp.json()["redirect_url"] == "/"
    parts["analyst"].refresh_from_db()
    assert parts["analyst"].connected is False
    assert parts["analyst"].session_key.startswith("left-")

    # Host ends active session at any moment
    end_resp = clients["host"].post(f"/play/{sess.room_code}/end/")
    assert end_resp.status_code == 200
    assert end_resp.json() == {"ok": True, "status": "LOST", "reason": "host_ended"}

    sess.refresh_from_db()
    assert sess.status == GameSession.Status.LOST
    assert sess.end_reason == "host_ended"

    # Verify hash-chain and deterministic replay remain completely clean
    buf = io.StringIO()
    call_command("verify_replay", sess.room_code, "--json", stdout=buf)
    report = json.loads(buf.getvalue())
    assert report["problems"] == []
    assert report["chain"] == "verified"
    assert report["replay"] == "verified"
    assert report["final_state"] == "match"
