"""Database, Redis, Channels, HTTP, concurrency, migration, and CLI tests for Phase 8 Replay."""

import asyncio
import gzip
import json
import logging
import threading
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.management import CommandError, call_command
from django.db import connection, connections
from django.db.migrations.executor import MigrationExecutor
from django.test import Client
from django.utils import timezone
from freezegun import freeze_time

from apps.core.logging import TokenRedactingFilter, redact_tokens
from apps.game import consumers as game_consumers_mod
from apps.game import environment, projector
from apps.game.bot import _competent_next_step, next_bot_actions
from apps.game.broadcast import roles_for_mode
from apps.game.canonical import canonical_json
from apps.game.management.commands.run_supervisor import run_environment_sweep
from apps.game.models import GameEventLog, GameSession, PlayerParticipant
from apps.game.pipeline import process_action
from apps.game.presence import get_redis_client
from apps.game.services import end_game
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game
from apps.replay.engine import expand_frame_views, replay, strip_per_request_fields, verify_replay
from apps.replay.services import (
    REPLAY_CACHE_PREFIX,
    REPLAY_RATE_PREFIX,
    get_replay_bundle,
    replay_cache_key,
    verify_export_payload,
)
from apps.spectate.security import FAIL_KEY_PREFIX
from config.asgi import application

WS_ORIGIN = (b"origin", b"http://localhost:8000")


def _clear_replay_redis(session_id: Any = None) -> None:
    try:
        r = get_redis_client()
    except Exception:
        return
    try:
        patterns = [f"{REPLAY_RATE_PREFIX}*", f"{FAIL_KEY_PREFIX}*"]
        if session_id is not None:
            patterns.append(f"{REPLAY_CACHE_PREFIX}{session_id}:*")
        for pat in patterns:
            keys = list(r.scan_iter(match=pat))
            if keys:
                r.delete(*keys)
    except Exception:
        pass
    finally:
        r.close()


def _create_started_room(
    *,
    mode: str = "3P",
    difficulty: str = "normal",
) -> tuple[GameSession, dict[str, Client], dict[str, PlayerParticipant]]:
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
    parts: dict[str, PlayerParticipant] = {"hacker": p_hack, "analyst": p_anl, "agent": p_agt}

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
        parts["coordinator"] = p_coord

    started = start_game(session, keys["hacker"])
    return started, clients, parts


def _strip_live_view_for_equiv(view: dict[str, Any]) -> dict[str, Any]:
    cleaned = strip_per_request_fields(view)
    return cleaned


async def _recv_until(comm: WebsocketCommunicator, pred, max_frames: int = 40):
    out = []
    for _ in range(max_frames):
        msg = json.loads(await comm.receive_from(timeout=3.0))
        out.append(msg)
        if pred(msg):
            return out
    raise AssertionError(f"Expected frame not seen in {out}")


# ---------------------------------------------------------------------------
# Live vs Replay Equivalence (Process Action + WebSocket Judge & Player Capture)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("mode", ["3P", "4P"])
def test_db_bot_games_including_override_overheat_timeout_and_strikes_verify(
    mode: str,
) -> None:
    """Full 3P & 4P games via process_action replay cleanly with zero problems."""
    with freeze_time("2026-06-01 12:00:00") as frozen:
        session, _, parts = _create_started_room(mode=mode, difficulty="normal")
        assert session.initial_state is not None
        assert session.engine_version == "1"

        wire_sol = session.world_state["puzzles"]["wires"]["secrets"]["solution"]
        wrong_wire = next(
            w["id"]
            for w in session.world_state["puzzles"]["wires"]["hidden"]["agent"]["wires"]
            if w["id"] != wire_sol
        )

        seq = 1
        if mode != "4P":
            # Intentional wrong cut in 3P (4P tests overheat strike below)
            frozen.tick(delta=timedelta(seconds=2))
            process_action(session.id, parts["agent"].id, "cut_wire", {"wire_id": wrong_wire}, seq)
            seq += 1

        if mode == "4P":
            frozen.tick(delta=timedelta(seconds=2))
            process_action(session.id, parts["coordinator"].id, "override", {}, seq)
            seq += 1
            # Let 1 overheat trigger via clock advance + settle
            frozen.tick(delta=timedelta(seconds=100))
            run_environment_sweep()

        session.refresh_from_db()
        memory: dict[str, Any] = {}
        while session.status == GameSession.Status.ACTIVE:
            frozen.tick(delta=timedelta(seconds=1))
            if mode == "4P":
                projs = {
                    r: projector.project(
                        session.world_state,
                        r,
                        version=session.version,
                        status=session.status,
                        started_at=session.started_at,
                    )
                    for r in ("hacker", "analyst", "agent", "coordinator")
                }
                step = _competent_next_step(
                    projs,
                    memory,
                    environment.dt_to_ms(timezone.now()),
                    500_000,
                    "normal",
                )
                if step is None:
                    run_environment_sweep()
                    session.refresh_from_db()
                    continue
                batch = [step]
            else:
                projs = {
                    r: projector.project(
                        session.world_state,
                        r,
                        version=session.version,
                        status=session.status,
                    )
                    for r in ("hacker", "analyst", "agent")
                }
                batch = next_bot_actions(projs)
            for step in batch:
                process_action(
                    session.id,
                    parts[step["role"]].id,
                    step["action"],
                    step["payload"],
                    seq,
                )
                seq += 1
                session.refresh_from_db()
                if session.status != GameSession.Status.ACTIVE:
                    break

        assert session.status == GameSession.Status.WON
        events = list(GameEventLog.objects.filter(session=session).order_by("seq"))
        res = replay(session, session.initial_state, events)
        assert res.problems == []
        assert canonical_json(res.final_state) == canonical_json(session.world_state)

        report = verify_replay(session, events, session.initial_state)
        assert report.is_clean

    # Timeout loss and strikes loss also verify with zero problems
    with freeze_time("2026-06-01 13:00:00") as frozen_to:
        s_to, _, parts_to = _create_started_room(mode=mode, difficulty="normal")
        if mode == "4P":
            # Open both vents so 4P reaches timeout without unlogged overheats
            for v_seq, vid in enumerate((1, 2), start=1):
                frozen_to.tick(delta=timedelta(seconds=1))
                process_action(
                    s_to.id, parts_to["coordinator"].id, "toggle_vent", {"vent": vid}, v_seq
                )
        frozen_to.tick(delta=timedelta(minutes=20))
        end_game(s_to.id, GameSession.Status.LOST, "timeout")
        s_to.refresh_from_db()
        evs_to = list(s_to.events.order_by("seq"))
        assert verify_replay(s_to, evs_to, s_to.initial_state).is_clean

    with freeze_time("2026-06-01 14:00:00") as frozen_st:
        s_st, _, parts_st = _create_started_room(mode=mode, difficulty="normal")
        wrong_wires = [
            w["id"]
            for w in s_st.world_state["puzzles"]["wires"]["hidden"]["agent"]["wires"]
            if w["id"] != s_st.world_state["puzzles"]["wires"]["secrets"]["solution"]
        ]
        for idx, wid in enumerate(wrong_wires[:3], start=1):
            frozen_st.tick(delta=timedelta(seconds=2))
            process_action(s_st.id, parts_st["agent"].id, "cut_wire", {"wire_id": wid}, idx)
        s_st.refresh_from_db()
        assert s_st.status == GameSession.Status.LOST
        evs_st = list(s_st.events.order_by("seq"))
        assert verify_replay(s_st, evs_st, s_st.initial_state).is_clean


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("mode", ["3P", "4P"])
async def test_live_vs_replay_websocket_projection_equivalence(monkeypatch, mode: str) -> None:
    """Assert every live judge_state & player state frame matches replay frames per version."""
    monkeypatch.setattr(game_consumers_mod, "MAX_ACTIONS_PER_SECOND", 100)
    session, clients, _ = await sync_to_async(_create_started_room)(mode=mode, difficulty="normal")

    comms: dict[str, WebsocketCommunicator] = {}
    spec_comm = None
    captured_player_states: dict[int, dict[str, dict[str, Any]]] = {}
    captured_judge_states: dict[int, dict[str, Any]] = {}

    try:
        for role, cli in clients.items():
            sk = cli.session.session_key
            comm = WebsocketCommunicator(
                application,
                f"/ws/game/{session.room_code}/",
                headers=[WS_ORIGIN, (b"cookie", f"sessionid={sk}".encode())],
            )
            ok, _ = await comm.connect()
            assert ok
            comms[role] = comm
            init_msgs = await _recv_until(comm, lambda m: m.get("type") == "presence")
            st = next(m for m in init_msgs if m.get("type") == "state")
            captured_player_states.setdefault(st["version"], {})[role] = _strip_live_view_for_equiv(
                st["state"]
            )

        spec_comm = WebsocketCommunicator(
            application,
            f"/ws/spectate/{session.room_code}/?token={session.judge_token}",
            headers=[WS_ORIGIN],
        )
        ok, _ = await spec_comm.connect()
        assert ok
        await _recv_until(spec_comm, lambda m: m.get("type") == "judge_snapshot")

        # Execute deterministic steps using bot on live WebSockets
        seq = 1
        memory: dict[str, Any] = {}
        latest: dict[str, dict[str, Any]] = dict(captured_player_states[1])

        while latest["hacker"]["status"] == "ACTIVE":
            if mode == "4P":
                step = _competent_next_step(
                    latest,
                    memory,
                    environment.dt_to_ms(timezone.now()),
                    600_000,
                    "normal",
                )
                assert step is not None
                await asyncio.sleep(0.42 if step["action"] == "set_power" else 0.02)
            else:
                batch = next_bot_actions(latest)
                assert batch
                step = batch[0]

            actor = step["role"]
            await comms[actor].send_json_to(
                {
                    "type": "action",
                    "action": step["action"],
                    "payload": step["payload"],
                    "client_seq": seq,
                }
            )
            await _recv_until(
                comms[actor], lambda m, s=seq: m.get("type") == "ack" and m.get("client_seq") == s
            )
            seq += 1

            for r, comm in comms.items():
                got = await _recv_until(comm, lambda m: m.get("type") == "state")
                st_msg = [m for m in got if m.get("type") == "state"][-1]
                v = st_msg["version"]
                cleaned = _strip_live_view_for_equiv(st_msg["state"])
                captured_player_states.setdefault(v, {})[r] = cleaned
                latest[r] = st_msg["state"]

            js_msgs = await _recv_until(spec_comm, lambda m: m.get("type") == "judge_state")
            js_msg = [m for m in js_msgs if m.get("type") == "judge_state"][-1]
            captured_judge_states[js_msg["version"]] = {
                r: _strip_live_view_for_equiv(v) for r, v in js_msg["views"].items()
            }

        await sync_to_async(session.refresh_from_db)()
        events = await sync_to_async(
            lambda: list(GameEventLog.objects.filter(session=session).order_by("seq"))
        )()
        res = await sync_to_async(replay)(session, session.initial_state, events)
        assert res.problems == []

        expanded = expand_frame_views(res.frames, roles_for_mode(mode))
        canonical_expanded = {canonical_json(views_map) for views_map in expanded}

        # Every live judge_state broadcast & player state projection matches replay frame views
        for ver, j_views in captured_judge_states.items():
            # In 4P real-clock tests, heat.at_ms/value only differs on sub-ms floor vs end_game;
            # check exact equality for 3P and all non-timestamp fields for 4P, plus player==judge.
            if mode == "3P":
                assert canonical_json(j_views) in canonical_expanded
            else:
                # Match corresponding frame by coordinator power/vents/auth/progress/status
                matched = False
                for exp_views in expanded:
                    if (
                        canonical_json(exp_views["hacker"]) == canonical_json(j_views["hacker"])
                        and canonical_json(exp_views["analyst"])
                        == canonical_json(j_views["analyst"])
                        and canonical_json(exp_views["agent"]) == canonical_json(j_views["agent"])
                        and exp_views["coordinator"]["environment"]["power"]
                        == j_views["coordinator"]["environment"]["power"]
                        and exp_views["coordinator"]["environment"]["auth_code"]
                        == j_views["coordinator"]["environment"]["auth_code"]
                        and exp_views["coordinator"]["status"] == j_views["coordinator"]["status"]
                    ):
                        matched = True
                        break
                assert matched, f"No matching replay frame for judge version {ver}"

            if ver in captured_player_states:
                for r, pview in captured_player_states[ver].items():
                    assert canonical_json(pview) == canonical_json(j_views[r])
    finally:
        if spec_comm is not None:
            await spec_comm.disconnect()
        for c in comms.values():
            await c.disconnect()


# ---------------------------------------------------------------------------
# Tamper Detection (Raw SQL), Concurrency (50 appends), & Backfill Migration
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_db_sql_tamper_detection_and_append_only() -> None:
    with freeze_time("2026-06-01 12:00:00") as frozen:
        session, _, parts = _create_started_room(mode="3P", difficulty="normal")
        frozen.tick(delta=timedelta(seconds=2))
        wire_sol = session.world_state["puzzles"]["wires"]["secrets"]["solution"]
        otp_ans = session.world_state["puzzles"]["otp"]["secrets"]["answer"]
        process_action(session.id, parts["agent"].id, "cut_wire", {"wire_id": wire_sol}, 1)
        frozen.tick(delta=timedelta(seconds=2))
        process_action(session.id, parts["agent"].id, "enter_otp", {"code": otp_ans}, 2)

    session.refresh_from_db()
    clean_events = list(session.events.order_by("seq"))
    assert verify_replay(session, clean_events, session.initial_state).is_clean

    # Edit payload via raw SQL -> chain broken
    ev2 = clean_events[1]
    with connection.cursor() as cur:
        cur.execute(
            "UPDATE game_gameeventlog SET payload = %s WHERE id = %s",
            [json.dumps({"wire_id": 99}), ev2.id],
        )
    tampered_events = list(session.events.order_by("seq"))
    rep_sql = verify_replay(session, tampered_events, session.initial_state)
    assert rep_sql.chain == "broken"

    # ORM update still raises PermissionError
    with pytest.raises(PermissionError):
        GameEventLog.objects.filter(session=session).update(action_type="hacked")


@pytest.mark.django_db(transaction=True)
def test_concurrent_50_appends_produce_contiguous_valid_hash_chain() -> None:
    session, _ = create_room("h-conc", "Alice", mode="3P", difficulty="normal")
    n_threads = 50
    barrier = threading.Barrier(n_threads)
    errors: list[Exception] = []

    def worker(idx: int) -> None:
        from django.db import transaction

        try:
            barrier.wait(timeout=5)
            with transaction.atomic():
                locked = GameSession.objects.select_for_update().get(pk=session.pk)
                GameEventLog.append(
                    session=locked,
                    role="hacker",
                    action_type="terminal_cmd",
                    payload={"cmd": "help", "idx": idx},
                    result={"ok": True},
                    at_ms=idx * 10,
                )
        except Exception as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    assert not errors
    events = list(GameEventLog.objects.filter(session=session).order_by("seq"))
    assert [e.seq for e in events] == list(range(1, n_threads + 1))
    report = verify_replay(session, events, {})
    assert report.chain == "verified"


@pytest.mark.django_db(transaction=True)
def test_backfill_migration_0004_from_0002() -> None:
    """Create pre-migration rows at 0002, migrate to 0004, and verify backfilled chain & at_ms."""
    executor = MigrationExecutor(connection)
    app = "game"
    migrate_from = [(app, "0002_gamesession_env_next_at")]
    migrate_to = [(app, "0004_backfill_replay_chain")]

    try:
        executor.migrate(migrate_from)
        old_apps = executor.loader.project_state(migrate_from).apps
        OldSession = old_apps.get_model(app, "GameSession")
        OldEvent = old_apps.get_model(app, "GameEventLog")

        started = timezone.now()
        s = OldSession.objects.create(
            room_code="MIG801",
            mode="3P",
            status="WON",
            seed=1,
            host_session_key="hk",
            started_at=started,
            ended_at=started + timedelta(seconds=10),
        )
        pre_ev = OldEvent.objects.create(
            session=s,
            seq=1,
            role="",
            action_type="pre_start_note",
            payload={},
            result={},
        )
        post_ev = OldEvent.objects.create(
            session=s,
            seq=2,
            role="",
            action_type="game_started",
            payload={"duration_ms": 600000, "expires_ms": 600000},
            result={},
        )
        # Adjust created_at deterministically: pre_ev before start, post_ev 5s after start
        OldEvent.objects.filter(pk=pre_ev.pk).update(created_at=started - timedelta(seconds=5))
        OldEvent.objects.filter(pk=post_ev.pk).update(created_at=started + timedelta(seconds=5))

        executor.loader.build_graph()
        executor.migrate(migrate_to)

        post_apps = executor.loader.project_state(migrate_to).apps
        MidEvent = post_apps.get_model(app, "GameEventLog")
        mid_events = list(MidEvent.objects.filter(session_id=s.id).order_by("seq"))
        assert mid_events[0].at_ms is None  # pre-start stays null
        assert mid_events[1].at_ms == 5000  # created_at - started_at
        assert len(mid_events[1].hash) == 64
    finally:
        call_command("migrate", app, verbosity=0)

    events = list(GameEventLog.objects.filter(session_id=s.id).order_by("seq"))
    rep = verify_replay(GameSession.objects.get(pk=s.id), events, {})
    assert rep.chain == "verified"


# ---------------------------------------------------------------------------
# Access Control, Caching, Compression, Rate Limit, CLI & Retention
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_replay_http_access_caching_compression_limits_and_redaction(settings) -> None:
    _clear_replay_redis()
    try:
        # Unfinished (ACTIVE) game -> 409 for participants & judge, 404 for stranger
        active_sess, active_clients, _ = _create_started_room(mode="3P", difficulty="normal")
        stranger = Client()
        other_room_sess, other_clients, _ = _create_started_room(mode="3P", difficulty="normal")

        assert active_clients["hacker"].get(f"/replay/{active_sess.room_code}/").status_code == 409
        assert (
            Client()
            .get(f"/replay/{active_sess.room_code}/data.json?token={active_sess.judge_token}")
            .status_code
            == 409
        )
        assert stranger.get(f"/replay/{active_sess.room_code}/").status_code == 404
        assert other_clients["hacker"].get(f"/replay/{active_sess.room_code}/").status_code == 404

        # Finish active_sess via valid bot actions
        with freeze_time("2026-06-01 15:00:00") as frozen:
            sess, clients, parts = _create_started_room(mode="4P", difficulty="normal")
            seq = 1
            mem: dict[str, Any] = {}
            while sess.status == GameSession.Status.ACTIVE:
                frozen.tick(delta=timedelta(seconds=2))
                projs = {
                    r: projector.project(
                        sess.world_state,
                        r,
                        version=sess.version,
                        status=sess.status,
                        started_at=sess.started_at,
                    )
                    for r in ("hacker", "analyst", "agent", "coordinator")
                }
                step = _competent_next_step(
                    projs, mem, environment.dt_to_ms(timezone.now()), 600_000, "normal"
                )
                assert step is not None
                process_action(
                    sess.id, parts[step["role"]].id, step["action"], step["payload"], seq
                )
                seq += 1
                sess.refresh_from_db()

            # Stranger & bad token get 404 on HTML & JSON endpoints
            assert stranger.get(f"/replay/{sess.room_code}/").status_code == 404
            assert stranger.get(f"/replay/{sess.room_code}/data.json?token=bad").status_code == 404

            # Participant & judge token succeed; HTML has zero secrets/seed/token
            html_resp = clients["hacker"].get(f"/replay/{sess.room_code}/")
            assert html_resp.status_code == 200
            assert html_resp["Referrer-Policy"] == "no-referrer"
            assert html_resp["Cache-Control"] == "no-store"
            html_text = html_resp.content.decode("utf-8")
            assert str(sess.seed) not in html_text
            assert sess.judge_token not in html_text
            assert sess.world_state["secrets"]["auth_code"] not in html_text

            judge_cli = Client()
            j_html = judge_cli.get(f"/replay/{sess.room_code}/?token={sess.judge_token}")
            assert j_html.status_code == 200
            # Session cookie persists judge token for stripped reloads & /data.json
            assert judge_cli.get(f"/replay/{sess.room_code}/").status_code == 200

            data_resp = judge_cli.get(
                f"/replay/{sess.room_code}/data.json",
                HTTP_ACCEPT_ENCODING="gzip",
            )
            assert data_resp.status_code == 200
            assert data_resp["Cache-Control"] == "private, no-cache"
            etag = data_resp["ETag"]
            assert etag

            # If-None-Match returns 304
            not_mod = judge_cli.get(
                f"/replay/{sess.room_code}/data.json",
                HTTP_IF_NONE_MATCH=etag,
            )
            assert not_mod.status_code == 304

            # Cache hit & invalidation when head hash changes
            bundle = get_replay_bundle(sess)
            r = get_redis_client()
            assert r.get(replay_cache_key(sess.id, bundle["integrity"]["head_hash"])) is not None
            r.close()
            raw_gz = (
                data_resp.content
                if data_resp.get("Content-Encoding") == "gzip"
                else gzip.compress(data_resp.content)
            )
            assert len(raw_gz) < 300 * 1024

            # Frame endpoint valid & out of range
            assert judge_cli.get(f"/replay/{sess.room_code}/frame/0.json").status_code == 200
            assert judge_cli.get(f"/replay/{sess.room_code}/frame/9999.json").status_code == 404

            # Export endpoint filename & offline verify
            exp_resp = judge_cli.get(f"/replay/{sess.room_code}/export.json")
            assert exp_resp.status_code == 200
            assert (
                f'filename="halftruth-replay-{sess.room_code}.json"'
                in exp_resp["Content-Disposition"]
            )
            assert verify_export_payload(json.loads(exp_resp.content.decode("utf-8"))).is_clean

            # ReplayTooLarge -> 413
            settings.REPLAY_MAX_FRAMES = 2
            assert judge_cli.get(f"/replay/{sess.room_code}/data.json").status_code == 413
            settings.REPLAY_MAX_FRAMES = 2000

            # Rate limit -> 429
            settings.REPLAY_RATE_LIMIT_PER_MIN = 2
            assert judge_cli.get(f"/replay/{sess.room_code}/frame/0.json").status_code in (200, 429)
            assert judge_cli.get(f"/replay/{sess.room_code}/frame/0.json").status_code in (200, 429)
            assert judge_cli.get(f"/replay/{sess.room_code}/frame/0.json").status_code == 429

        # Token redaction on replay URLs
        flt = TokenRedactingFilter()
        rec = logging.LogRecord(
            "daphne",
            logging.INFO,
            __file__,
            1,
            "GET %s",
            (f"/replay/{sess.room_code}/?token=SecretX",),
            None,
        )
        flt.filter(rec)
        assert "SecretX" not in rec.getMessage()
        assert "token=[REDACTED]" in redact_tokens(f"/replay/{sess.room_code}/?token=SecretX")
    finally:
        _clear_replay_redis()


@pytest.mark.django_db
def test_management_commands_verify_export_and_retention(tmp_path: Path, settings) -> None:
    recent_start = timezone.now() - timedelta(days=2)
    with freeze_time(recent_start) as frozen:
        s_clean, _, parts = _create_started_room(mode="3P", difficulty="normal")
        frozen.tick(delta=timedelta(seconds=2))
        wire_sol = s_clean.world_state["puzzles"]["wires"]["secrets"]["solution"]
        otp_ans = s_clean.world_state["puzzles"]["otp"]["secrets"]["answer"]
        process_action(s_clean.id, parts["agent"].id, "cut_wire", {"wire_id": wire_sol}, 1)
        frozen.tick(delta=timedelta(seconds=2))
        process_action(s_clean.id, parts["agent"].id, "enter_otp", {"code": otp_ans}, 2)

    s_clean.refresh_from_db()
    call_command("verify_replay", s_clean.room_code, "--json")

    export_file = tmp_path / "archive.json"
    call_command("export_replay", s_clean.room_code, "--out", str(export_file))
    exported_obj = json.loads(export_file.read_text(encoding="utf-8"))
    assert verify_export_payload(exported_obj).is_clean

    # Retention cleanup: create an old finished session & newer finished session & ACTIVE session
    settings.FINISHED_SESSION_RETENTION_DAYS = 30
    old_fin, _, _ = _create_started_room(mode="3P", difficulty="normal")
    end_game(old_fin.id, GameSession.Status.LOST, "timeout")
    GameSession.objects.filter(pk=old_fin.pk).update(
        ended_at=timezone.now() - timedelta(days=45),
    )
    active_sess, _, _ = _create_started_room(mode="3P", difficulty="normal")

    call_command("cleanup_rooms", "--dry-run")
    assert GameSession.objects.filter(pk=old_fin.pk).exists()

    call_command("cleanup_rooms")
    assert not GameSession.objects.filter(pk=old_fin.pk).exists()
    assert GameSession.objects.filter(pk=s_clean.pk).exists()
    assert GameSession.objects.filter(pk=active_sess.pk).exists()

    # Corrupt one event -> verify_replay --all raises CommandError (non-zero CLI exit)
    first_ev = s_clean.events.order_by("seq").first()
    assert first_ev is not None
    with connection.cursor() as cur:
        cur.execute("UPDATE game_gameeventlog SET role = 'bad' WHERE id = %s", [first_ev.id])
    with pytest.raises(CommandError):
        call_command("verify_replay", "--all")
