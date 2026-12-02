"""Traffic-level zero-leak audit across scripted 3P & 4P games (50 CI / 500 nightly seeds)."""

import json
import os
from typing import Any

import pytest
from django.test import Client

from apps.game import environment, projector
from apps.game.bot import _competent_next_step, next_bot_actions
from apps.game.models import GameSession
from apps.game.pipeline import process_action
from apps.game.services import end_game
from apps.game.validator import _prune_benign_numeric_fields


def _forbidden_strings_for_role(session: GameSession, role: str) -> set[str]:
    secrets_map = projector.collect_secret_values(session.world_state)
    forbidden: set[str] = {session.judge_token, str(session.seed)}
    for owner, vals in secrets_map.items():
        if owner == role:
            continue
        if owner == "solution":
            for v in vals:
                if len(v) >= 4:
                    forbidden.add(v)
            continue
        if owner == "hacker_header" and role in ("hacker", "analyst"):
            continue
        if owner in ("analyst_thresholds", "coordinator_env"):
            continue
        for v in vals:
            if len(v) >= 3:
                forbidden.add(v)
    return forbidden


def _assert_no_role_leaks(payload_obj: Any, session: GameSession, role: str) -> None:
    pruned_raw = json.dumps(_prune_benign_numeric_fields(payload_obj))
    for secret in _forbidden_strings_for_role(session, role):
        assert secret not in pruned_raw, f"Leaked '{secret}' to role='{role}'"
    if role != "coordinator" and session.mode == "4P":
        auth_code = session.world_state.get("secrets", {}).get("auth_code")
        if auth_code:
            assert auth_code not in pruned_raw
    if role == "coordinator" and session.mode == "4P":
        assert "ops_manual" not in pruned_raw
        assert "env_thresholds" not in pruned_raw


def test_traffic_leak_audit_multi_seed_offline() -> None:
    """T1: Audit projected role views across 50 seeds (or LEAK_AUDIT_SEEDS env) cleanly offline."""
    from apps.game.generator import generate_valid_state

    seed_count = int(os.environ.get("LEAK_AUDIT_SEEDS", "50"))
    for idx in range(seed_count):
        mode = "4P" if idx % 2 == 0 else "3P"
        diff = ("easy", "normal", "hard")[idx % 3]
        state = generate_valid_state(seed=10_000 + idx, mode=mode, difficulty=diff)
        secrets_map = projector.collect_secret_values(state)
        roles = (
            ("hacker", "analyst", "agent", "coordinator")
            if mode == "4P"
            else ("hacker", "analyst", "agent")
        )
        for role in roles:
            proj = projector.project(state, role, version=1, status="ACTIVE")
            pruned = json.dumps(_prune_benign_numeric_fields(proj))
            for owner, vals in secrets_map.items():
                if owner == role:
                    continue
                if owner == "solution":
                    for v in vals:
                        if len(v) >= 4:
                            assert v not in pruned
                    continue
                if owner == "hacker_header" and role in ("hacker", "analyst"):
                    continue
                if owner in ("analyst_thresholds", "coordinator_env"):
                    continue
                for v in vals:
                    if len(v) >= 3:
                        assert v not in pruned
            if role != "coordinator" and mode == "4P":
                assert state["secrets"]["auth_code"] not in pruned


@pytest.mark.django_db
def test_traffic_leak_audit_full_http_and_ws_broadcast_db(monkeypatch) -> None:
    """T1: Capture live HTTP views and all WS broadcast frames for 3P & 4P full games."""
    captured_ws: list[tuple[str, dict[str, Any]]] = []

    class _RecordingLayer:
        async def group_send(self, group: str, msg: dict[str, Any]) -> None:
            captured_ws.append((group, msg))

    monkeypatch.setattr("apps.game.broadcast.get_channel_layer", lambda: _RecordingLayer())

    for mode in ("3P", "4P"):
        captured_ws.clear()
        c_h, c_a, c_g = Client(), Client(), Client()
        r1 = c_h.post("/room/create/", {"nickname": "Host", "mode": mode, "difficulty": "normal"})
        code = r1["Location"].strip("/").split("/")[-1]
        c_a.post("/room/join/", {"room_code": code, "nickname": "Anl"})
        c_g.post("/room/join/", {"room_code": code, "nickname": "Agt"})
        clients = {"hacker": c_h, "analyst": c_a, "agent": c_g}
        if mode == "4P":
            c_c = Client()
            c_c.post("/room/join/", {"room_code": code, "nickname": "Coord"})
            clients["coordinator"] = c_c

        for r, cli in clients.items():
            cli.post(
                f"/room/{code}/role/",
                data=json.dumps({"action": "claim", "role": r}),
                content_type="application/json",
            )
            cli.post(
                f"/room/{code}/ready/",
                data=json.dumps({"ready": True}),
                content_type="application/json",
            )

        # Audit lobby snapshot HTTP for zero judge_token / seed
        session = GameSession.objects.get(room_code=code)
        snap = c_a.get(f"/room/{code}/snapshot/").json()
        assert session.judge_token not in json.dumps(snap)
        assert str(session.seed) not in json.dumps(snap)

        c_h.post(f"/room/{code}/start/")
        session.refresh_from_db()

        # Audit /play/ HTML for every role
        for r, cli in clients.items():
            html = cli.get(f"/play/{code}/").content.decode("utf-8")
            _assert_no_role_leaks({"html": html}, session, r)

        # Play to completion capturing every role WS state broadcast
        parts = {p.role: p.id for p in session.participants.all() if p.role}
        memory_4p: dict[str, Any] = {}
        seq = 1
        while session.status == GameSession.Status.ACTIVE:
            projections = {
                r: projector.project(
                    session.world_state,
                    r,
                    version=session.version,
                    status=session.status,
                    started_at=session.started_at,
                )
                for r in clients
            }
            if mode == "4P":
                now_ms = environment.dt_to_ms(session.started_at) if session.started_at else 0
                step = _competent_next_step(projections, memory_4p, now_ms, 720_000, "normal")
                batch = [step] if step else []
            else:
                batch = next_bot_actions(projections)
            assert batch
            for step in batch:
                process_action(
                    session.id, parts[step["role"]], step["action"], step["payload"], client_seq=seq
                )
                seq += 1
                session.refresh_from_db()
                if session.status != GameSession.Status.ACTIVE:
                    break
            if seq > 200:
                end_game(session.id, GameSession.Status.LOST, "timeout")
                break

        for group, msg in captured_ws:
            if group.endswith("_judge"):
                continue
            for role_name in ("hacker", "analyst", "agent", "coordinator"):
                if group.endswith(f"_{role_name}") and msg.get("type") == "game.state":
                    _assert_no_role_leaks(msg["state"], session, role_name)
                elif msg.get("type") == "game.event":
                    # Broadcast team events must never contain judge_token or solution secrets
                    raw_ev = json.dumps(msg)
                    assert session.judge_token not in raw_ev
                    assert str(session.seed) not in raw_ev
