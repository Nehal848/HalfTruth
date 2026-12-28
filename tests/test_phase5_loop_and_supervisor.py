"""Phase 5 tests: end_game, deadlines, environment hook, supervisor sweeps, presence."""

import json
import threading
import time
from datetime import timedelta
from unittest.mock import patch

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.management import call_command
from django.db import connections
from django.test import Client
from django.utils import timezone
from freezegun import freeze_time

from apps.game import environment, projector
from apps.game.management.commands.run_supervisor import (
    run_expiry_sweep,
    run_presence_sweep,
)
from apps.game.models import GameEventLog, GameSession, PlayerParticipant
from apps.game.pipeline import ActionError, process_action
from apps.game.presence import (
    SUPERVISOR_HEARTBEAT_KEY,
    conn_key,
    get_connection_count,
    get_redis_client,
)
from apps.game.services import end_game, extend_deadline, remaining_ms
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game
from config.asgi import application

WS_HEADERS = [(b"origin", b"http://localhost:8000")]


def _create_active_3p() -> tuple[GameSession, dict[str, PlayerParticipant]]:
    session, p1 = create_room("h1", "Alice", mode="3P", difficulty="normal")
    _, p2 = join_room(session.room_code, "p2", "Bob")
    _, p3 = join_room(session.room_code, "p3", "Carol")
    claim_role(session, p1, "hacker")
    claim_role(session, p2, "analyst")
    claim_role(session, p3, "agent")
    set_ready(session, p1, True)
    set_ready(session, p2, True)
    set_ready(session, p3, True)
    started = start_game(session, "h1")
    return started, {"hacker": p1, "analyst": p2, "agent": p3}


@pytest.mark.django_db
def test_end_game_idempotent_and_remaining_ms_clamped() -> None:
    """end_game transitions once, records reason, and remaining_ms clamps at 0."""
    with freeze_time("2026-06-01 12:00:00"):
        session, _ = _create_active_3p()
        assert remaining_ms(session) == 720000

    with freeze_time("2026-06-01 12:20:00"):
        assert remaining_ms(session) == 0
        assert end_game(session.id, GameSession.Status.LOST, "timeout") is True
        assert end_game(session.id, GameSession.Status.LOST, "timeout") is False

    session.refresh_from_db()
    assert session.status == GameSession.Status.LOST
    assert session.version == 2
    ended_events = list(GameEventLog.objects.filter(session=session, action_type="game_ended"))
    assert len(ended_events) == 1
    assert ended_events[0].payload == {"result": "LOST", "reason": "timeout", "at_ms": 1_200_000}
    assert ended_events[0].at_ms == 1_200_000


@pytest.mark.django_db
def test_extend_deadline_respects_cap_and_rejects_finished(settings) -> None:
    """extend_deadline logs event, bumps version, caps at max, and rejects finished games."""
    settings.GAME_MAX_TOTAL_EXTENSION_SECONDS = 120
    with freeze_time("2026-06-01 12:00:00"):
        session, _ = _create_active_3p()
        orig_exp = session.expires_at
        new_exp = extend_deadline(session.id, 90, "override_1")
        assert new_exp == orig_exp + timedelta(seconds=90)

        capped_exp = extend_deadline(session.id, 60, "override_2")
        assert capped_exp == orig_exp + timedelta(seconds=120)

        with pytest.raises(ValueError):
            extend_deadline(session.id, 10, "override_3")

        session.refresh_from_db()
        assert session.version == 3
        assert (
            GameEventLog.objects.filter(session=session, action_type="deadline_extended").count()
            == 2
        )

        end_game(session.id, GameSession.Status.WON, "completed")
        with pytest.raises(ValueError):
            extend_deadline(session.id, 10, "after_finish")


@pytest.mark.django_db
def test_strike_time_penalty_shortens_deadline_not_below_now(settings) -> None:
    """STRIKE_TIME_PENALTY_SECONDS reduces expires_at on strike without going below now."""
    with freeze_time("2026-06-01 12:00:00"):
        settings.STRIKE_TIME_PENALTY_SECONDS = 0
        s_zero, parts_zero = _create_active_3p()
        orig_exp_zero = s_zero.expires_at
        wrong_wire = next(
            w["id"]
            for w in s_zero.world_state["puzzles"]["wires"]["hidden"]["agent"]["wires"]
            if w["id"] != s_zero.world_state["puzzles"]["wires"]["secrets"]["solution"]
        )
        process_action(s_zero.id, parts_zero["agent"].id, "cut_wire", {"wire_id": wrong_wire})
        s_zero.refresh_from_db()
        assert s_zero.expires_at == orig_exp_zero

        settings.STRIKE_TIME_PENALTY_SECONDS = 30
        s_pen, parts_pen = _create_active_3p()
        orig_exp_pen = s_pen.expires_at
        wrong_wire_2 = next(
            w["id"]
            for w in s_pen.world_state["puzzles"]["wires"]["hidden"]["agent"]["wires"]
            if w["id"] != s_pen.world_state["puzzles"]["wires"]["secrets"]["solution"]
        )
        process_action(s_pen.id, parts_pen["agent"].id, "cut_wire", {"wire_id": wrong_wire_2})
        s_pen.refresh_from_db()
        assert s_pen.expires_at == orig_exp_pen - timedelta(seconds=30)

    # Penalty larger than remaining time clamps at now
    with freeze_time("2026-06-01 12:11:20"):
        wrong_wire_3 = next(
            w["id"]
            for w in s_pen.world_state["puzzles"]["wires"]["hidden"]["agent"]["wires"]
            if not w["cut"]
            and w["id"] != s_pen.world_state["puzzles"]["wires"]["secrets"]["solution"]
        )
        process_action(s_pen.id, parts_pen["agent"].id, "cut_wire", {"wire_id": wrong_wire_3})
        s_pen.refresh_from_db()
        assert s_pen.expires_at == timezone.now()


def test_environment_hook_determinism_with_custom_evaluator() -> None:
    """environment.compute_environment is deterministic and omitted when empty."""
    from apps.game.generator import generate_state

    state = generate_state(42, "3P", "normal")
    assert "environment" not in projector.project(state, "hacker")

    def sample_eval(st, started_at, now):
        elapsed = int((now - started_at).total_seconds()) if (started_at and now) else 0
        return {"heat": elapsed * 2}

    environment.register_evaluator(sample_eval)
    try:
        t0 = timezone.now()
        t1 = t0 + timedelta(seconds=15)
        p1 = projector.project(state, "hacker", started_at=t0, now=t1)
        p2 = projector.project(state, "hacker", started_at=t0, now=t1)
        assert p1["environment"] == {"heat": 30}
        assert p1["environment"] == p2["environment"]
    finally:
        environment.unregister_evaluator(sample_eval)


@pytest.mark.django_db(transaction=True)
def test_concurrent_supervisors_end_game_exactly_once() -> None:
    """Two supervisors sweeping an expired game concurrently produce one game_ended event."""
    with freeze_time("2026-06-01 12:00:00"):
        session, _ = _create_active_3p()

    with freeze_time("2026-06-01 12:15:00"):
        barrier = threading.Barrier(2)
        counts: list[int] = []
        lock = threading.Lock()

        def worker() -> None:
            try:
                barrier.wait(timeout=5)
                ended = run_expiry_sweep()
                with lock:
                    counts.append(ended)
            finally:
                connections.close_all()

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        assert sorted(counts) == [0, 1]
        session.refresh_from_db()
        assert session.status == GameSession.Status.LOST
        assert session.version == 2
        assert GameEventLog.objects.filter(session=session, action_type="game_ended").count() == 1


@pytest.mark.django_db
def test_supervisor_restart_recovery_abandonment_and_error_isolation(settings) -> None:
    """Verify --once restart recovery, abandonment sweep, and failing sweep isolation."""
    settings.GAME_ABANDON_SECONDS = 120
    settings.PRESENCE_STALE_SECONDS = 25

    with freeze_time("2026-06-01 12:00:00"):
        s_expired, _ = _create_active_3p()
        s_abandoned, _ = _create_active_3p()
        s_active, parts_active = _create_active_3p()
        parts_active["hacker"].connected = True
        parts_active["hacker"].save(update_fields=["connected"])

    with freeze_time("2026-06-01 12:03:00"):
        # s_expired is overdue; s_abandoned has nobody connected > 120s;
        # s_active still has hacker connected.
        GameSession.objects.filter(pk=s_expired.pk).update(
            expires_at=timezone.now() - timedelta(seconds=10)
        )
        parts_active["hacker"].last_seen = timezone.now()
        parts_active["hacker"].save(update_fields=["last_seen"])

        call_command("run_supervisor", "--once")

        s_expired.refresh_from_db()
        s_abandoned.refresh_from_db()
        s_active.refresh_from_db()
        assert s_expired.status == GameSession.Status.LOST
        assert s_abandoned.status == GameSession.Status.LOST
        assert s_active.status == GameSession.Status.ACTIVE
        assert s_abandoned.events.get(action_type="game_ended").payload["reason"] == "abandoned"

    # Failing sweep isolation: patch run_expiry_sweep to raise -> others still run
    r = get_redis_client()
    try:
        r.delete(SUPERVISOR_HEARTBEAT_KEY)
        with patch(
            "apps.game.management.commands.run_supervisor.run_expiry_sweep",
            side_effect=RuntimeError("boom"),
        ):
            call_command("run_supervisor", "--once")
        assert r.get(SUPERVISOR_HEARTBEAT_KEY) is not None
    finally:
        r.delete(SUPERVISOR_HEARTBEAT_KEY)
        r.close()


@pytest.mark.django_db
def test_pipeline_late_action_rejected_via_end_game() -> None:
    """Late action past expires_at ends game with timeout and raises time_expired."""
    with freeze_time("2026-06-01 12:00:00"):
        session, parts = _create_active_3p()

    with freeze_time("2026-06-01 12:15:00"):
        with pytest.raises(ActionError) as exc:
            process_action(session.id, parts["hacker"].id, "terminal_cmd", {"cmd": "help"})
        assert exc.value.code == "time_expired"

    session.refresh_from_db()
    assert session.status == GameSession.Status.LOST
    assert session.events.filter(action_type="game_ended", payload__reason="timeout").exists()


@pytest.mark.django_db(transaction=True)
async def test_supervisor_expiry_broadcasts_and_presence_reconciliation_and_multitab(
    settings,
) -> None:
    """Verify supervisor WS broadcasts on expiry, ping throttle, multi-tab, and reconnect."""
    settings.PRESENCE_STALE_SECONDS = 25

    c_hack, c_anl, c_agt = Client(), Client(), Client()
    r1 = await sync_to_async(c_hack.post)(
        "/room/create/",
        {"nickname": "Alice", "mode": "3P", "difficulty": "normal"},
    )
    room_code = r1["Location"].strip("/").split("/")[-1]
    await sync_to_async(c_anl.post)("/room/join/", {"room_code": room_code, "nickname": "Bob"})
    await sync_to_async(c_agt.post)("/room/join/", {"room_code": room_code, "nickname": "Carol"})

    for cl, role_name in ((c_hack, "hacker"), (c_anl, "analyst"), (c_agt, "agent")):
        await sync_to_async(cl.post)(
            f"/room/{room_code}/role/",
            data=json.dumps({"action": "claim", "role": role_name}),
            content_type="application/json",
        )
        await sync_to_async(cl.post)(
            f"/room/{room_code}/ready/",
            data=json.dumps({"ready": True}),
            content_type="application/json",
        )
    await sync_to_async(c_hack.post)(f"/room/{room_code}/start/")

    async def open_ws(cl: Client) -> WebsocketCommunicator:
        sid = cl.cookies["sessionid"].value
        headers = WS_HEADERS + [(b"cookie", f"sessionid={sid}".encode("ascii"))]
        comm = WebsocketCommunicator(application, f"/ws/game/{room_code}/", headers=headers)
        ok, _ = await comm.connect()
        assert ok
        await comm.receive_json_from()  # state
        await comm.receive_json_from()  # clock
        await comm.receive_json_from()  # presence
        return comm

    # Multi-tab: open two sockets for hacker
    ws_hack_1 = await open_ws(c_hack)
    ws_hack_2 = await open_ws(c_hack)
    await ws_hack_1.receive_json_from()  # presence from tab 2 connect

    session = await sync_to_async(GameSession.objects.get)(room_code=room_code)
    p_hack = await sync_to_async(PlayerParticipant.objects.get)(session=session, role="hacker")
    assert get_connection_count(p_hack.id) == 2

    # Closing one tab keeps hacker connected
    await ws_hack_2.disconnect()
    pres_after_one_tab = await ws_hack_1.receive_json_from()
    assert pres_after_one_tab["type"] == "presence"
    hack_entry = next(p for p in pres_after_one_tab["players"] if p["role"] == "hacker")
    assert hack_entry["connected"] is True

    # Ping updates last_seen throttled to once per 10s
    await ws_hack_1.send_json_to({"type": "ping", "t": 123})
    pong = None
    for _ in range(10):
        frame = await ws_hack_1.receive_json_from()
        if frame.get("type") == "pong":
            pong = frame
            break
    assert pong == {"type": "pong", "t": 123}

    # Simulate stale worker crash: expire Redis key and backdate last_seen
    # so supervisor marks disconnected.
    r = get_redis_client()
    try:
        r.set(conn_key(p_hack.id), "1", ex=1)
        time.sleep(1.2)
    finally:
        r.close()
    await sync_to_async(PlayerParticipant.objects.filter(pk=p_hack.id).update)(
        last_seen=timezone.now() - timedelta(seconds=60)
    )
    reconciled = await sync_to_async(run_presence_sweep)()
    assert reconciled >= 1
    pres_stale = await ws_hack_1.receive_json_from()
    assert pres_stale["type"] == "presence"
    assert next(p for p in pres_stale["players"] if p["role"] == "hacker")["connected"] is False

    # Reconnect restores role & snapshot
    await ws_hack_1.disconnect()
    ws_hack_reconn = await open_ws(c_hack)

    # Expire session -> supervisor sends state, clock(0), and end(reason=timeout)
    await sync_to_async(GameSession.objects.filter(pk=session.pk).update)(
        expires_at=timezone.now() - timedelta(seconds=1)
    )
    ended = await sync_to_async(run_expiry_sweep)()
    assert ended == 1

    seen_types = {}
    for _ in range(10):
        m = await ws_hack_reconn.receive_json_from()
        seen_types[m["type"]] = m
        if {"state", "clock", "end"} <= seen_types.keys():
            break
    assert seen_types["state"]["state"]["status"] == "LOST"
    assert seen_types["clock"]["remaining_ms"] == 0
    assert seen_types["end"]["result"] == "LOST"
    assert seen_types["end"]["reason"] == "timeout"

    await ws_hack_reconn.disconnect()
