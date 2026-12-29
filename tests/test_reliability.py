"""Database reliability, Redis outage survival, query budgets, and payload size tests (T6, T10)."""

import json
from unittest.mock import AsyncMock, patch

import pytest
from django.db import OperationalError, connection
from django.test.utils import CaptureQueriesContext

from apps.game import projector
from apps.game.broadcast import build_judge_payload
from apps.game.consumers import GameConsumer
from apps.game.management.commands.run_supervisor import run_environment_sweep, run_expiry_sweep
from apps.game.metrics import collect_metrics_snapshot
from apps.game.models import GameEventLog, GameSession
from apps.game.pipeline import ActionError, process_action
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game


def _start_4p_room() -> tuple[GameSession, dict[str, int]]:
    session, p1 = create_room("h1", "Alice", mode="4P", difficulty="hard")
    _, p2 = join_room(session.room_code, "p2", "Bob")
    _, p3 = join_room(session.room_code, "p3", "Carol")
    _, p4 = join_room(session.room_code, "p4", "Dave")
    for part, r in ((p1, "hacker"), (p2, "analyst"), (p3, "agent"), (p4, "coordinator")):
        claim_role(session, part, r)
        set_ready(session, part, True)
    started = start_game(session, "h1")
    return started, {"hacker": p1.id, "analyst": p2.id, "agent": p3.id, "coordinator": p4.id}


@pytest.mark.django_db
def test_lock_timeout_returns_retry_hint() -> None:
    """T10: DB lock timeout rolls back transaction cleanly and returns retryable ActionError."""
    session, pids = _start_4p_room()
    cause = Exception("lock timeout")
    cause.sqlstate = "55P03"  # type: ignore[attr-defined]
    err = OperationalError("canceling statement due to lock timeout")
    err.__cause__ = cause

    with patch("apps.game.pipeline.GameSession.objects.select_for_update") as mock_sfw:
        mock_sfw.return_value.get.side_effect = err
        with pytest.raises(ActionError) as exc_info:
            process_action(
                session.id, pids["hacker"], "terminal_cmd", {"cmd": "help"}, client_seq=1
            )

    assert exc_info.value.code == "internal"
    assert exc_info.value.feedback == {"retry": True}
    assert GameEventLog.objects.filter(session=session, action_type="terminal_cmd").count() == 0


@pytest.mark.django_db(transaction=True)
def test_broadcast_survives_redis_outage_post_commit() -> None:
    """T10: process_action commits safely even if Redis group_send fails post-commit."""
    session, pids = _start_4p_room()

    with patch("apps.game.broadcast.get_channel_layer") as mock_cl:
        mock_cl.return_value.group_send = AsyncMock(
            side_effect=ConnectionError("Redis unavailable")
        )
        res = process_action(
            session.id,
            pids["hacker"],
            "terminal_cmd",
            {"cmd": "help"},
            client_seq=1,
        )

    assert res.feedback["cmd"] == "help"
    assert GameEventLog.objects.filter(session=session, action_type="terminal_cmd").count() == 1


@pytest.mark.django_db
def test_query_count_budgets() -> None:
    """T6/T10: Hot DB paths stay strictly within per-operation query budgets."""
    session, pids = _start_4p_room()

    with CaptureQueriesContext(connection) as q_action:
        process_action(session.id, pids["hacker"], "terminal_cmd", {"cmd": "help"}, client_seq=1)
    assert len(q_action) <= 8

    with CaptureQueriesContext(connection) as q_bundle:
        GameConsumer._build_snapshot_bundle(session, "hacker")
    assert len(q_bundle) <= 4

    with CaptureQueriesContext(connection) as q_judge:
        build_judge_payload(session)
    assert len(q_judge) <= 4

    with CaptureQueriesContext(connection) as q_exp:
        run_expiry_sweep()
    assert len(q_exp) <= 4

    with CaptureQueriesContext(connection) as q_env:
        run_environment_sweep()
    assert len(q_env) <= 4


@pytest.mark.django_db
def test_payload_byte_budgets() -> None:
    """T6: 4P Hard role views <= 8 KB, judge_state <= 40 KB, metrics <= 2 KB."""
    session, _ = _start_4p_room()
    for role in ("hacker", "analyst", "agent", "coordinator"):
        view = projector.project(
            session.world_state, role, version=session.version, status=session.status
        )
        assert len(json.dumps(view).encode("utf-8")) <= 8192

    jp = build_judge_payload(session)
    judge_msg = {
        "type": "judge_state",
        "version": jp["version"],
        "views": jp["views"],
        "full": jp["full"],
        "answer_key": jp["answer_key"],
        "status": session.status,
    }
    assert len(json.dumps(judge_msg).encode("utf-8")) <= 40960

    metrics = collect_metrics_snapshot(session)
    assert len(json.dumps(metrics).encode("utf-8")) <= 2048
