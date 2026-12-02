"""Tests for Phase 6 Spectator / Judge dashboard, security, metrics, and load isolation."""

import asyncio
import json
import logging
import statistics
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.management import call_command
from django.test import Client
from django.utils import timezone

from apps.core.logging import TokenRedactingFilter, redact_tokens
from apps.game import consumers as game_consumers_mod
from apps.game import projector
from apps.game.broadcast import build_answer_key
from apps.game.events import compute_event_t_ms, derive_event_tag
from apps.game.generator import generate_state
from apps.game.metrics import (
    SPEC_TTL_SECONDS,
    collect_metrics_snapshot,
    compute_percentiles,
    get_spectator_count,
    metric_key,
    spec_key,
)
from apps.game.models import GameSession
from apps.game.pipeline import process_action
from apps.game.presence import get_redis_client
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game
from apps.spectate.security import FAIL_KEY_PREFIX
from config.asgi import application

WS_ORIGIN = (b"origin", b"http://localhost:8000")
FAIL_LOCALHOST_KEY = f"{FAIL_KEY_PREFIX}127.0.0.1"


def _clear_judge_fail_key() -> None:
    try:
        client = get_redis_client()
    except Exception:
        return
    try:
        client.delete(FAIL_LOCALHOST_KEY, f"{FAIL_KEY_PREFIX}unknown")
    except Exception:
        pass
    finally:
        client.close()


def _cleanup_session_redis_keys(session_id: Any) -> None:
    try:
        client = get_redis_client()
    except Exception:
        return
    try:
        client.delete(
            spec_key(session_id),
            metric_key(session_id, "ack_ms"),
            metric_key(session_id, "pipeline_ms"),
            metric_key(session_id, "broadcast_ms"),
        )
    except Exception:
        pass
    finally:
        client.close()


def _setup_clients_and_room(
    *,
    mode: str = "3P",
    difficulty: str = "normal",
    start: bool = True,
) -> tuple[GameSession, dict[str, Client], dict[str, Any]]:
    clients = {"hacker": Client(), "analyst": Client(), "agent": Client()}
    if mode == "4P":
        clients["coordinator"] = Client()

    keys: dict[str, str] = {}
    for role, cli in clients.items():
        sess = cli.session
        sess["_init"] = role
        sess.save()
        keys[role] = sess.session_key

    session, p_hack = create_room(keys["hacker"], "Alice", mode=mode, difficulty=difficulty)
    _, p_anl = join_room(session.room_code, keys["analyst"], "Bob")
    _, p_agt = join_room(session.room_code, keys["agent"], "Carol")
    participants = {"hacker": p_hack, "analyst": p_anl, "agent": p_agt}

    claim_role(session, p_hack, "hacker")
    claim_role(session, p_anl, "analyst")
    claim_role(session, p_agt, "agent")
    set_ready(session, p_hack, True)
    set_ready(session, p_anl, True)
    set_ready(session, p_agt, True)

    if mode == "4P":
        _, p_coord = join_room(session.room_code, keys["coordinator"], "Dave")
        claim_role(session, p_coord, "coordinator")
        set_ready(session, p_coord, True)
        participants["coordinator"] = p_coord

    if start:
        session = start_game(session, keys["hacker"])
    return session, clients, participants


def _player_headers(cli: Client) -> list[tuple[bytes, bytes]]:
    sk = cli.session.session_key
    return [WS_ORIGIN, (b"cookie", f"sessionid={sk}".encode())]


async def _recv_until(
    comm: WebsocketCommunicator,
    predicate,
    *,
    timeout: float = 3.0,
    max_frames: int = 30,
) -> list[dict[str, Any]]:
    frames: list[dict[str, Any]] = []
    for _ in range(max_frames):
        raw = await comm.receive_from(timeout=timeout)
        msg = json.loads(raw)
        frames.append(msg)
        if predicate(msg):
            return frames
    raise AssertionError(f"Did not receive matching frame within {max_frames} frames: {frames}")


# ---------------------------------------------------------------------------
# Pure unit tests (no DB or Redis required)
# ---------------------------------------------------------------------------


def test_build_answer_key_extracts_exact_wire_and_otp_solutions() -> None:
    state = generate_state(seed=12345, mode="3P", difficulty="normal")
    key = build_answer_key(state)

    assert key["strikes_allowed"] == state["max_strikes"]
    assert key["strikes_used"] == 0

    wires_expected = state["puzzles"]["wires"]["secrets"]["solution"]
    assert key["wires"]["solution_id"] == wires_expected
    assert key["wires"]["wire"] is not None
    assert key["wires"]["wire"]["id"] == wires_expected
    assert key["wires"]["fired_rule_index"] >= 1
    assert key["wires"]["fired_rule_text"]

    otp_expected = state["puzzles"]["otp"]["secrets"]["answer"]
    assert key["otp"]["answer"] == otp_expected
    assert key["otp"]["cipher"] == state["puzzles"]["otp"]["secrets"]["cipher"]
    assert key["otp"]["shift_pattern"]


def test_compute_percentiles_math() -> None:
    assert compute_percentiles([]) == {"p50": 0.0, "p95": 0.0, "max": 0.0, "n": 0}
    assert compute_percentiles([12.345]) == {"p50": 12.35, "p95": 12.35, "max": 12.35, "n": 1}

    stats = compute_percentiles([float(i) for i in range(1, 101)])
    assert stats["n"] == 100
    assert stats["p50"] == 50.0
    assert stats["p95"] == 95.0
    assert stats["max"] == 100.0
    assert stats["p95"] >= stats["p50"]
    assert stats["max"] >= stats["p95"]


def test_event_tag_and_t_ms() -> None:
    assert derive_event_tag("cut_wire", {"wire_id": 1}, {"result": "wrong"}) == "strike"
    assert derive_event_tag("cut_wire", {"wire_id": 2}, {"result": "disarmed"}) == "solve"
    assert derive_event_tag("enter_otp", {"code": "000000"}, {"result": "rejected"}) == "strike"
    assert derive_event_tag("enter_otp", {"code": "123456"}, {"result": "accepted"}) == "solve"
    assert derive_event_tag("terminal_cmd", {"cmd": "diag"}, {"ok": True}) == "reveal"
    assert derive_event_tag("terminal_cmd", {"cmd": "scan"}, {"ok": True}) == "reveal"
    assert derive_event_tag("terminal_cmd", {"cmd": "status"}, {"ok": True}) == "action"
    assert derive_event_tag("game_started", {}, {}) == "system"

    started = timezone.now()
    assert compute_event_t_ms(started + timedelta(seconds=12, milliseconds=345), started) == 12345
    assert compute_event_t_ms(started - timedelta(seconds=5), started) == 0
    assert compute_event_t_ms(None, started) == 0


def test_token_redacting_filter_strips_tokens() -> None:
    assert (
        redact_tokens("GET /spectate/ABC123/?token=secretToken123 HTTP/1.1")
        == "GET /spectate/ABC123/?token=[REDACTED] HTTP/1.1"
    )
    assert (
        redact_tokens("WSCONNECT /ws/spectate/ABC123/?foo=1&token=xyz_99&bar=2")
        == "WSCONNECT /ws/spectate/ABC123/?foo=1&token=[REDACTED]&bar=2"
    )

    flt = TokenRedactingFilter()
    record = logging.LogRecord(
        name="daphne.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Request %s",
        args=("/ws/spectate/RM9999/?token=TopSecretJudgeTok",),
        exc_info=None,
    )
    assert flt.filter(record) is True
    rendered = record.getMessage()
    assert "TopSecretJudgeTok" not in rendered
    assert "token=[REDACTED]" in rendered


def test_spectate_templates_and_js_have_no_action_send_calls() -> None:
    root = Path(__file__).resolve().parent.parent
    files = list((root / "templates" / "spectate").glob("*.html")) + list(
        (root / "static" / "js" / "halftruth" / "spectate").glob("*.js")
    )
    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert "x-html" not in text, f"Forbidden x-html in {path}"
        assert ".act(" not in text, f"Forbidden .act( call in {path}"
        assert 'type: "action"' not in text, f"Forbidden action dispatch in {path}"
        assert "type: 'action'" not in text, f"Forbidden action dispatch in {path}"


# ---------------------------------------------------------------------------
# HTTP, security, auth, hub, and WebSocket integration tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_spectate_http_security_headers_404_parity_and_session_refresh() -> None:
    _clear_judge_fail_key()
    try:
        session, _, _ = _setup_clients_and_room(mode="3P", start=True)
        anon = Client()

        missing_room_resp = anon.get("/spectate/NOPE99/?token=wrong")
        bad_token_resp = anon.get(f"/spectate/{session.room_code}/?token=wrong-token")
        no_token_resp = anon.get(f"/spectate/{session.room_code}/")

        for resp in (missing_room_resp, bad_token_resp, no_token_resp):
            assert resp.status_code == 404
            assert resp.content == b"Not found."
            assert resp["Referrer-Policy"] == "no-referrer"
            assert resp["Cache-Control"] == "no-store"
            assert resp["X-Robots-Tag"] == "noindex"

        ok_resp = anon.get(f"/spectate/{session.room_code}/?token={session.judge_token}")
        assert ok_resp.status_code == 200
        assert ok_resp["Referrer-Policy"] == "no-referrer"
        assert ok_resp["Cache-Control"] == "no-store"
        assert ok_resp["X-Robots-Tag"] == "noindex"
        assert "ht-judge-bootstrap" in ok_resp.content.decode()

        # Same-tab refresh after JS history.replaceState strips ?token= uses stored session fallback
        refresh_resp = anon.get(f"/spectate/{session.room_code}/")
        assert refresh_resp.status_code == 200

        # A fresh client without cookie still gets 404
        assert Client().get(f"/spectate/{session.room_code}/").status_code == 404
    finally:
        _clear_judge_fail_key()
        if "session" in locals():
            _cleanup_session_redis_keys(session.id)


@pytest.mark.django_db
def test_spectate_metrics_json_auth_and_payload() -> None:
    _clear_judge_fail_key()
    session, _, _ = _setup_clients_and_room(mode="3P", start=True)
    try:
        cli = Client()
        # Session fallback alone is not accepted on metrics.json; ?token= is required
        ok_dash = cli.get(f"/spectate/{session.room_code}/?token={session.judge_token}")
        assert ok_dash.status_code == 200
        assert cli.get(f"/spectate/{session.room_code}/metrics.json").status_code == 404

        resp = cli.get(f"/spectate/{session.room_code}/metrics.json?token={session.judge_token}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["type"] == "metrics"
        assert set(["ack_ms", "pipeline_ms", "broadcast_ms", "redis_ms", "db_ms"]).issubset(data)
        assert "connections" in data
        assert "supervisor" in data
    finally:
        _clear_judge_fail_key()
        _cleanup_session_redis_keys(session.id)


@pytest.mark.django_db
def test_spectate_rate_limit_429_after_10_bad_attempts() -> None:
    _clear_judge_fail_key()
    session, _, _ = _setup_clients_and_room(mode="3P", start=True)
    try:
        cli = Client()
        for _ in range(9):
            r = cli.get(f"/spectate/{session.room_code}/?token=bad")
            assert r.status_code == 404

        r10 = cli.get(f"/spectate/{session.room_code}/?token=bad")
        assert r10.status_code == 429

        # Once throttled, even a valid token is blocked with 429 until window expires
        r_valid = cli.get(f"/spectate/{session.room_code}/?token={session.judge_token}")
        assert r_valid.status_code == 429
    finally:
        _clear_judge_fail_key()
        _cleanup_session_redis_keys(session.id)


@pytest.mark.django_db
def test_judge_hub_staff_only_and_create_judge_user_command() -> None:
    from django.contrib.auth import get_user_model

    _clear_judge_fail_key()
    session, _, _ = _setup_clients_and_room(mode="3P", start=True)
    try:
        anon = Client()
        assert anon.get("/judge/").status_code == 404

        User = get_user_model()
        User.objects.create_user(username="player_regular", password="pw", is_staff=False)
        non_staff = Client()
        assert non_staff.login(username="player_regular", password="pw")
        assert non_staff.get("/judge/").status_code == 404

        call_command("create_judge_user", username="judge_user", password="strong-pw")
        # Idempotent re-run
        call_command("create_judge_user", username="judge_user", password="strong-pw-2")

        staff_cli = Client()
        assert staff_cli.login(username="judge_user", password="strong-pw-2")
        hub_resp = staff_cli.get("/judge/")
        assert hub_resp.status_code == 200
        assert hub_resp["Referrer-Policy"] == "no-referrer"
        body = hub_resp.content.decode()
        assert session.room_code in body
        assert f"/spectate/{session.room_code}/?token={session.judge_token}" in body
    finally:
        _clear_judge_fail_key()
        _cleanup_session_redis_keys(session.id)


@pytest.mark.django_db(transaction=True)
async def test_rotate_judge_link_host_only_revokes_token_and_ws() -> None:
    await sync_to_async(_clear_judge_fail_key)()
    session, clients, _ = await sync_to_async(_setup_clients_and_room)(mode="3P", start=True)
    old_token = session.judge_token

    try:
        non_host_resp = await sync_to_async(clients["analyst"].post)(
            f"/room/{session.room_code}/judge-link/rotate/"
        )
        assert non_host_resp.status_code == 403

        spec_comm = WebsocketCommunicator(
            application,
            f"/ws/spectate/{session.room_code}/?token={old_token}",
            headers=[WS_ORIGIN],
        )
        ok, _ = await spec_comm.connect()
        assert ok
        await _recv_until(spec_comm, lambda m: m.get("type") == "judge_snapshot")

        rot_resp = await sync_to_async(clients["hacker"].post)(
            f"/room/{session.room_code}/judge-link/rotate/"
        )
        assert rot_resp.status_code == 200
        rot_data = rot_resp.json()

        await sync_to_async(session.refresh_from_db)()
        assert session.judge_token != old_token
        assert session.judge_token in rot_data["judge_url"]

        frames = await _recv_until(spec_comm, lambda m: m.get("type") == "revoked")
        assert any(f.get("type") == "revoked" for f in frames)
        close_msg = await spec_comm.receive_output(timeout=3.0)
        assert close_msg["type"] == "websocket.close"
        assert close_msg["code"] == 4410

        # Old HTTP token now gets 404
        assert (
            await sync_to_async(Client().get)(f"/spectate/{session.room_code}/?token={old_token}")
        ).status_code == 404
    finally:
        await sync_to_async(_clear_judge_fail_key)()
        await sync_to_async(_cleanup_session_redis_keys)(session.id)


@pytest.mark.django_db(transaction=True)
async def test_spectator_consumer_auth_close_codes_and_read_only_enforcement() -> None:
    await sync_to_async(_clear_judge_fail_key)()
    session, _, _ = await sync_to_async(_setup_clients_and_room)(mode="3P", start=True)

    try:
        bad_room = WebsocketCommunicator(
            application,
            "/ws/spectate/ZZZZ99/?token=abc",
            headers=[WS_ORIGIN],
        )
        ok, code = await bad_room.connect()
        assert not ok
        assert code == 4404

        bad_tok = WebsocketCommunicator(
            application,
            f"/ws/spectate/{session.room_code}/?token=nope",
            headers=[WS_ORIGIN],
        )
        ok, code = await bad_tok.connect()
        assert not ok
        assert code == 4401

        before_participants = await sync_to_async(session.participants.count)()
        before_events = await sync_to_async(session.events.count)()
        before_version = session.version

        spec = WebsocketCommunicator(
            application,
            f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
            headers=[WS_ORIGIN],
        )
        ok, _ = await spec.connect()
        assert ok
        init_frames = await _recv_until(spec, lambda m: m.get("type") == "clock")
        assert any(m.get("type") == "judge_snapshot" for m in init_frames)

        assert await sync_to_async(session.participants.count)() == before_participants
        assert await sync_to_async(session.events.count)() == before_events

        # Ping and sync work without mutating game state
        await spec.send_to(text_data=json.dumps({"type": "ping", "t": 123456}))
        pong_frames = await _recv_until(spec, lambda m: m.get("type") == "pong")
        pong = pong_frames[-1]
        assert pong["t"] == 123456
        assert isinstance(pong["server_t"], int)

        await spec.send_to(text_data=json.dumps({"type": "sync"}))
        sync_frames = await _recv_until(spec, lambda m: m.get("type") == "judge_snapshot")
        assert sync_frames[-1]["version"] == before_version

        # Wait >1s so per-second rate limit doesn't mask the 5 read-only violation strikes
        await asyncio.sleep(1.1)
        for idx in range(5):
            await spec.send_to(
                text_data=json.dumps(
                    {
                        "type": "action",
                        "action": "cut_wire",
                        "payload": {"wire_id": 1},
                        "client_seq": idx + 1,
                    }
                )
            )
            err_frames = await _recv_until(spec, lambda m: m.get("type") == "error")
            assert err_frames[-1]["code"] == "read_only"

        close_msg = await spec.receive_output(timeout=3.0)
        assert close_msg["type"] == "websocket.close"
        assert close_msg["code"] == 4403

        await sync_to_async(session.refresh_from_db)()
        assert session.version == before_version
        assert await sync_to_async(session.events.count)() == before_events
    finally:
        await sync_to_async(_clear_judge_fail_key)()
        await sync_to_async(_cleanup_session_redis_keys)(session.id)


@pytest.mark.django_db(transaction=True)
async def test_spectator_vs_player_isolation_and_no_secret_leaks() -> None:
    await sync_to_async(_clear_judge_fail_key)()
    session, clients, _ = await sync_to_async(_setup_clients_and_room)(mode="3P", start=True)

    otp_answer = session.world_state["puzzles"]["otp"]["secrets"]["answer"]
    wire_solution = session.world_state["puzzles"]["wires"]["secrets"]["solution"]
    secrets_map = projector.collect_secret_values(session.world_state)

    player_comms = {}
    player_frames: dict[str, list[dict[str, Any]]] = {r: [] for r in clients}
    spec_comm = None

    try:
        for role, cli in clients.items():
            comm = WebsocketCommunicator(
                application,
                f"/ws/game/{session.room_code}/",
                headers=_player_headers(cli),
            )
            ok, _ = await comm.connect()
            assert ok
            player_comms[role] = comm
            player_frames[role].extend(
                await _recv_until(comm, lambda m: m.get("type") == "presence")
            )

        spec_comm = WebsocketCommunicator(
            application,
            f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
            headers=[WS_ORIGIN],
        )
        ok, _ = await spec_comm.connect()
        assert ok

        assert await sync_to_async(get_spectator_count)(session.id) == 1
        snap_frames = await _recv_until(spec_comm, lambda m: m.get("type") == "judge_snapshot")
        snap = snap_frames[-1]
        assert set(snap["views"].keys()) == {"hacker", "analyst", "agent"}
        assert snap["answer_key"]["otp"]["answer"] == otp_answer
        assert snap["answer_key"]["wires"]["solution_id"] == wire_solution
        assert "secrets" in snap["full"]["state"]["puzzles"]["wires"]

        # Hacker runs diag (tag=reveal)
        await player_comms["hacker"].send_to(
            text_data=json.dumps(
                {
                    "type": "action",
                    "action": "terminal_cmd",
                    "payload": {"cmd": "diag"},
                    "client_seq": 1,
                }
            )
        )
        player_frames["hacker"].extend(
            await _recv_until(player_comms["hacker"], lambda m: m.get("type") == "ack")
        )
        for role in ("analyst", "agent"):
            player_frames[role].extend(
                await _recv_until(player_comms[role], lambda m: m.get("type") == "state")
            )

        spec_reveal_frames = await _recv_until(
            spec_comm,
            lambda m: (
                m.get("type") == "judge_event" and m["event"].get("action_type") == "terminal_cmd"
            ),
        )
        diag_ev = [m["event"] for m in spec_reveal_frames if m.get("type") == "judge_event"][-1]
        assert diag_ev["tag"] == "reveal"
        assert isinstance(diag_ev["t_ms"], int) and diag_ev["t_ms"] >= 0

        # Agent cuts the right wire (tag=solve)
        await player_comms["agent"].send_to(
            text_data=json.dumps(
                {
                    "type": "action",
                    "action": "cut_wire",
                    "payload": {"wire_id": wire_solution},
                    "client_seq": 1,
                }
            )
        )
        for role, comm in player_comms.items():
            player_frames[role].extend(
                await _recv_until(comm, lambda m: m.get("type") == "state" and m["version"] >= 3)
            )
        solve_frames = await _recv_until(
            spec_comm,
            lambda m: (
                m.get("type") == "judge_event" and m["event"].get("action_type") == "cut_wire"
            ),
        )
        cut_ev = [m["event"] for m in solve_frames if m.get("type") == "judge_event"][-1]
        assert cut_ev["tag"] == "solve"

        # Verify zero judge leakage across ALL frames received by every player
        for _role, frames in player_frames.items():
            for frame in frames:
                ftype = frame.get("type", "")
                assert not ftype.startswith("judge_")
                assert ftype != "metrics"
                for forbidden_key in ("answer_key", "full", "views", "secrets"):
                    assert forbidden_key not in frame
                raw = json.dumps(frame)
                for secret_val in secrets_map.values():
                    assert str(secret_val) not in raw
    finally:
        if spec_comm is not None:
            await spec_comm.disconnect()
        for comm in player_comms.values():
            await comm.disconnect()
        await sync_to_async(_clear_judge_fail_key)()
        await sync_to_async(_cleanup_session_redis_keys)(session.id)

    assert await sync_to_async(get_spectator_count)(session.id) == 0


@pytest.mark.django_db(transaction=True)
async def test_spectator_waiting_lobby_transition_and_finished_room() -> None:
    await sync_to_async(_clear_judge_fail_key)()
    session, clients, _ = await sync_to_async(_setup_clients_and_room)(mode="3P", start=False)

    spec_wait = None
    spec_end = None
    try:
        spec_wait = WebsocketCommunicator(
            application,
            f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
            headers=[WS_ORIGIN],
        )
        ok, _ = await spec_wait.connect()
        assert ok
        wait_frames = await _recv_until(spec_wait, lambda m: m.get("type") == "lobby")
        assert wait_frames[-1]["snapshot"]["status"] == "WAITING"

        # Start room -> waiting spectator transitions live to judge_snapshot
        await sync_to_async(start_game)(session, clients["hacker"].session.session_key)
        live_frames = await _recv_until(spec_wait, lambda m: m.get("type") == "judge_snapshot")
        assert live_frames[-1]["session"]["status"] == "ACTIVE"

        # End room and connect another spectator after completion
        await sync_to_async(session.refresh_from_db)()
        wire_sol = session.world_state["puzzles"]["wires"]["secrets"]["solution"]
        otp_ans = session.world_state["puzzles"]["otp"]["secrets"]["answer"]
        p_agent = await sync_to_async(session.participants.get)(role="agent")
        await sync_to_async(process_action)(
            session.id, p_agent.id, "cut_wire", {"wire_id": wire_sol}, 1
        )
        await sync_to_async(process_action)(
            session.id, p_agent.id, "enter_otp", {"code": otp_ans}, 2
        )

        spec_end = WebsocketCommunicator(
            application,
            f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
            headers=[WS_ORIGIN],
        )
        ok, _ = await spec_end.connect()
        assert ok
        end_frames = await _recv_until(spec_end, lambda m: m.get("type") == "end")
        assert any(f.get("type") == "judge_snapshot" for f in end_frames)
        clock = [f for f in end_frames if f.get("type") == "clock"][-1]
        assert clock["remaining_ms"] == 0
        assert end_frames[-1]["result"] == "WON"
    finally:
        if spec_wait is not None:
            await spec_wait.disconnect()
        if spec_end is not None:
            await spec_end.disconnect()
        await sync_to_async(_clear_judge_fail_key)()
        await sync_to_async(_cleanup_session_redis_keys)(session.id)


@pytest.mark.django_db(transaction=True)
async def test_spectator_cap_20_enforced_and_ttl_expiry(settings) -> None:
    settings.WS_MAX_CONCURRENT_PER_IP = 100
    settings.WS_NEW_PER_MIN_PER_IP = 100
    await sync_to_async(_clear_judge_fail_key)()
    session, _, _ = await sync_to_async(_setup_clients_and_room)(mode="3P", start=True)
    specs: list[WebsocketCommunicator] = []
    extra_spec = None
    replacement_spec = None

    try:
        for _ in range(20):
            comm = WebsocketCommunicator(
                application,
                f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
                headers=[WS_ORIGIN],
            )
            ok, _ = await comm.connect()
            assert ok
            await _recv_until(comm, lambda m: m.get("type") == "judge_snapshot")
            specs.append(comm)

        assert await sync_to_async(get_spectator_count)(session.id) == 20

        # Check Redis TTL exists and matches SPEC_TTL_SECONDS
        def _get_ttl() -> int:
            c = get_redis_client()
            try:
                return int(c.ttl(spec_key(session.id)))
            finally:
                c.close()

        ttl = await sync_to_async(_get_ttl)()
        assert 0 < ttl <= SPEC_TTL_SECONDS

        # 21st connection is rejected with 4429
        extra_spec = WebsocketCommunicator(
            application,
            f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
            headers=[WS_ORIGIN],
        )
        ok, code = await extra_spec.connect()
        assert not ok
        assert code == 4429

        # Disconnecting one frees a slot for a new spectator
        closing = specs.pop()
        await closing.disconnect()
        await asyncio.sleep(0.05)

        replacement_spec = WebsocketCommunicator(
            application,
            f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
            headers=[WS_ORIGIN],
        )
        ok, _ = await replacement_spec.connect()
        assert ok
        await _recv_until(replacement_spec, lambda m: m.get("type") == "judge_snapshot")
    finally:
        for comm in specs:
            await comm.disconnect()
        if replacement_spec is not None:
            await replacement_spec.disconnect()
        await sync_to_async(_clear_judge_fail_key)()
        await sync_to_async(_cleanup_session_redis_keys)(session.id)


@pytest.mark.django_db(transaction=True)
async def test_metrics_measurement_accuracy() -> None:
    await sync_to_async(_clear_judge_fail_key)()
    session, clients, _ = await sync_to_async(_setup_clients_and_room)(mode="3P", start=True)
    await sync_to_async(_cleanup_session_redis_keys)(session.id)

    hack_comm = None
    try:
        hack_comm = WebsocketCommunicator(
            application,
            f"/ws/game/{session.room_code}/",
            headers=_player_headers(clients["hacker"]),
        )
        ok, _ = await hack_comm.connect()
        assert ok
        await _recv_until(hack_comm, lambda m: m.get("type") == "presence")

        n_actions = 5
        for idx in range(1, n_actions + 1):
            await hack_comm.send_to(
                text_data=json.dumps(
                    {
                        "type": "action",
                        "action": "terminal_cmd",
                        "payload": {"cmd": "status"},
                        "client_seq": idx,
                    }
                )
            )
            await _recv_until(
                hack_comm,
                lambda m, s=idx: m.get("type") == "ack" and m.get("client_seq") == s,
            )

        # Wait briefly for on_commit broadcast_state latency to settle in Redis
        await asyncio.sleep(0.05)
        snap = await sync_to_async(collect_metrics_snapshot)(session)
        assert snap["ack_ms"]["n"] == n_actions
        assert snap["pipeline_ms"]["n"] == n_actions
        assert snap["broadcast_ms"]["n"] >= n_actions
        assert snap["ack_ms"]["p95"] >= snap["ack_ms"]["p50"]
        assert snap["ack_ms"]["max"] >= snap["ack_ms"]["p95"]
        assert snap["redis_ms"] >= 0.0
        assert snap["db_ms"] >= 0.0
    finally:
        if hack_comm is not None:
            await hack_comm.disconnect()
        await sync_to_async(_clear_judge_fail_key)()
        await sync_to_async(_cleanup_session_redis_keys)(session.id)


@pytest.mark.slow
@pytest.mark.django_db(transaction=True)
async def test_spectator_broadcast_overhead_load_20_spectators(monkeypatch, settings) -> None:
    """Measure player ack turnaround with 0 vs 20 spectators across 200 actions."""
    settings.WS_MAX_CONCURRENT_PER_IP = 100
    settings.WS_NEW_PER_MIN_PER_IP = 100
    await sync_to_async(_clear_judge_fail_key)()
    monkeypatch.setattr(game_consumers_mod, "MAX_ACTIONS_PER_SECOND", 10_000)

    session, clients, _ = await sync_to_async(_setup_clients_and_room)(mode="3P", start=True)
    await sync_to_async(_cleanup_session_redis_keys)(session.id)

    player_comms = {}
    specs: list[WebsocketCommunicator] = []
    drain_tasks: list[asyncio.Task[None]] = []

    async def _drain_background(comm: WebsocketCommunicator) -> None:
        try:
            while True:
                await comm.receive_from(timeout=30.0)
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

    async def _measure_actions(start_seq: int, count: int) -> list[float]:
        latencies: list[float] = []
        for offset in range(count):
            seq = start_seq + offset
            t0 = time.perf_counter()
            await player_comms["hacker"].send_to(
                text_data=json.dumps(
                    {
                        "type": "action",
                        "action": "terminal_cmd",
                        "payload": {"cmd": "status"},
                        "client_seq": seq,
                    }
                )
            )
            await _recv_until(
                player_comms["hacker"],
                lambda m, s=seq: m.get("type") == "ack" and m.get("client_seq") == s,
                timeout=10.0,
                max_frames=50,
            )
            latencies.append((time.perf_counter() - t0) * 1000.0)
        return latencies

    try:
        for role, cli in clients.items():
            comm = WebsocketCommunicator(
                application,
                f"/ws/game/{session.room_code}/",
                headers=_player_headers(cli),
            )
            ok, _ = await comm.connect()
            assert ok
            player_comms[role] = comm
            await _recv_until(comm, lambda m: m.get("type") == "presence")
            if role != "hacker":
                drain_tasks.append(asyncio.create_task(_drain_background(comm)))

        baseline = await _measure_actions(1, 100)

        for _ in range(20):
            spec = WebsocketCommunicator(
                application,
                f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
                headers=[WS_ORIGIN],
            )
            ok, _ = await spec.connect()
            assert ok
            await _recv_until(spec, lambda m: m.get("type") == "judge_snapshot")
            specs.append(spec)
            drain_tasks.append(asyncio.create_task(_drain_background(spec)))

        with_20_specs = await _measure_actions(101, 100)

        p50_base = statistics.median(baseline)
        p50_load = statistics.median(with_20_specs)
        p95_load = compute_percentiles(with_20_specs)["p95"]

        assert len(baseline) == 100
        assert len(with_20_specs) == 100
        assert p95_load < 1500.0
        assert (p50_load - p50_base) < max(150.0, 5.0 * p50_base)
    finally:
        for t in drain_tasks:
            t.cancel()
        if drain_tasks:
            await asyncio.gather(*drain_tasks, return_exceptions=True)
        for comm in specs:
            await comm.disconnect()
        for comm in player_comms.values():
            await comm.disconnect()
        await sync_to_async(_clear_judge_fail_key)()
        await sync_to_async(_cleanup_session_redis_keys)(session.id)
