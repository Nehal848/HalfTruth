"""Phase 4 view, partial isolation, debug guard, and timing projection tests."""

import json

import pytest
from django.test import Client

from apps.game import projector
from apps.game.generator import generate_valid_state
from apps.game.models import GameSession
from apps.game.validator import _prune_benign_numeric_fields
from apps.lobby.services import create_room, join_room


def _setup_started_room(mode: str = "3P") -> tuple[str, dict[str, Client]]:
    c_hack, c_anl, c_agt = Client(), Client(), Client()
    r1 = c_hack.post("/room/create/", {"nickname": "Alice", "mode": mode, "difficulty": "normal"})
    room_code = r1["Location"].strip("/").split("/")[-1]
    c_anl.post("/room/join/", {"room_code": room_code, "nickname": "Bob"})
    c_agt.post("/room/join/", {"room_code": room_code, "nickname": "Carol"})

    clients = {"hacker": c_hack, "analyst": c_anl, "agent": c_agt}
    for role_name, cl in clients.items():
        cl.post(
            f"/room/{room_code}/role/",
            data=json.dumps({"action": "claim", "role": role_name}),
            content_type="application/json",
        )
        cl.post(
            f"/room/{room_code}/ready/",
            data=json.dumps({"ready": True}),
            content_type="application/json",
        )

    if mode == "4P":
        c_coord = Client()
        c_coord.post("/room/join/", {"room_code": room_code, "nickname": "Dave"})
        c_coord.post(
            f"/room/{room_code}/role/",
            data=json.dumps({"action": "claim", "role": "coordinator"}),
            content_type="application/json",
        )
        c_coord.post(
            f"/room/{room_code}/ready/",
            data=json.dumps({"ready": True}),
            content_type="application/json",
        )
        clients["coordinator"] = c_coord

    c_hack.post(f"/room/{room_code}/start/")
    return room_code, clients


def test_timing_duration_ms_in_all_projections() -> None:
    """timing.duration_ms is present in every player projection and judge projection."""
    state = generate_valid_state(seed=42, mode="4P", difficulty="normal")
    for role in ("hacker", "analyst", "agent", "coordinator"):
        proj = projector.project(state, role)
        assert proj["timing"] == {"duration_ms": 720000}
    judge = projector.project_judge(state)
    assert judge["timing"] == {"duration_ms": 720000}


@pytest.mark.django_db
def test_play_renders_only_requesting_role_partial_and_hides_secrets() -> None:
    """Each role receives only its own template partial and never other roles' secrets."""
    room_code, clients = _setup_started_room(mode="4P")
    session = GameSession.objects.get(room_code=room_code)
    secrets_map = projector.collect_secret_values(session.world_state)

    role_markers = {
        "hacker": 'data-role-panel="hacker"',
        "analyst": 'data-role-panel="analyst"',
        "agent": 'data-role-panel="agent"',
        "coordinator": 'data-role-panel="coordinator"',
    }
    extra_forbidden_for_non_analyst = "Field Manual Glossary"

    for role, cl in clients.items():
        resp = cl.get(f"/play/{room_code}/")
        assert resp.status_code == 200
        html = resp.content.decode("utf-8")

        assert role_markers[role] in html
        for other_role, marker in role_markers.items():
            if other_role != role:
                assert marker not in html
        if role != "analyst":
            assert extra_forbidden_for_non_analyst not in html

        assert session.judge_token not in html
        assert str(session.seed) not in html
        proj_pruned = json.dumps(
            _prune_benign_numeric_fields(projector.project(session.world_state, role))
        )
        for owner, values in secrets_map.items():
            if owner in (role, "solution"):
                continue
            if owner == "analyst_thresholds":
                if role != "analyst":
                    for val in values:
                        assert val not in proj_pruned
                continue
            if owner == "coordinator_env":
                if role != "coordinator":
                    for val in values:
                        assert val not in proj_pruned
                continue
            if owner == "hacker_header" and role in ("analyst", "hacker"):
                continue
            for val in values:
                assert val not in html
        for sol_val in secrets_map["solution"]:
            if len(sol_val) >= 4:
                assert sol_val not in html


@pytest.mark.django_db
def test_play_access_redirects_and_debug_gate(settings) -> None:
    """Verify redirects for strangers/role-less/waiting rooms and DEBUG-gated debug view."""
    session, host = create_room("host-1", "Alice", mode="3P")
    _, p2 = join_room(session.room_code, "p2", "Bob")
    _, p3 = join_room(session.room_code, "p3", "Carol")

    c_host = Client()
    c_host.get("/")
    # Create via HTTP so session cookie matches
    r1 = c_host.post("/room/create/", {"nickname": "Alice", "mode": "3P", "difficulty": "normal"})
    code = r1["Location"].strip("/").split("/")[-1]

    # WAITING redirects back to lobby
    assert c_host.get(f"/play/{code}/").status_code == 302

    # Stranger redirects to lobby
    stranger = Client()
    assert stranger.get(f"/play/{code}/").status_code == 302

    # Finish setup via HTTP
    c2, c3 = Client(), Client()
    c2.post("/room/join/", {"room_code": code, "nickname": "Bob"})
    c3.post("/room/join/", {"room_code": code, "nickname": "Carol"})
    for cl, role_name in ((c_host, "hacker"), (c2, "analyst"), (c3, "agent")):
        cl.post(
            f"/room/{code}/role/",
            data=json.dumps({"action": "claim", "role": role_name}),
            content_type="application/json",
        )
        cl.post(
            f"/room/{code}/ready/",
            data=json.dumps({"ready": True}),
            content_type="application/json",
        )
    c_host.post(f"/room/{code}/start/")

    settings.DEBUG = True
    assert c_host.get(f"/play/{code}/debug/").status_code == 200

    settings.DEBUG = False
    assert c_host.get(f"/play/{code}/debug/").status_code == 404
