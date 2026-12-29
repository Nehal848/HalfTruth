"""Integration, concurrency, and WebSocket consumer tests for the puzzle pipeline."""

import copy
import json
import random
import threading
from typing import Any

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.db import connections
from django.test import Client

from apps.game import projector
from apps.game.bot import _competent_next_step, next_bot_actions
from apps.game.models import GameEventLog, GameSession, PlayerParticipant
from apps.game.pipeline import ActionError, process_action
from apps.game.puzzles import registry
from apps.game.puzzles.base import InvalidPayload, Puzzle
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game
from config.asgi import application

WS_HEADERS = [(b"origin", b"http://localhost:8000")]


class _TestCounterPuzzle(Puzzle):
    """Test-only puzzle fixture used exclusively for concurrency testing."""

    key = "test_counter"
    roles = ("hacker",)
    actions = {"test_bump": ("hacker",)}

    def generate(self, rng: random.Random, mode: str, difficulty: str) -> dict[str, Any]:
        return {
            "public": {"count": 0},
            "secrets": {},
            "hidden": {},
            "status": "pending",
            "attempts": 0,
        }

    def project(self, pstate: dict[str, Any], role: str) -> dict[str, Any]:
        return {"count": pstate["public"]["count"], "status": pstate["status"]}

    def validate_payload(self, action: str, payload: dict[str, Any], *, ctx=None) -> None:
        _ = ctx
        if not isinstance(payload, dict):
            raise InvalidPayload("Payload must be a dict.")

    def apply(
        self,
        role: str,
        action: str,
        payload: dict[str, Any],
        pstate: dict[str, Any],
        *,
        ctx=None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        _ = ctx
        new_p = copy.deepcopy(pstate)
        new_p["public"]["count"] += 1
        return new_p, {"count": new_p["public"]["count"]}

    def is_solved(self, pstate: dict[str, Any]) -> bool:
        return pstate["status"] == "solved"

    def solve(self, pstate: dict[str, Any]) -> list[dict[str, Any]]:
        return []

    def alternatives(
        self,
        pstate: dict[str, Any],
        role: str,
        rng: random.Random,
        n: int,
    ) -> list[dict[str, Any]]:
        return []

    def solve_with_hidden(self, pstate: dict[str, Any], overrides: dict[str, Any]) -> frozenset:
        return frozenset()


@pytest.fixture
def registered_test_counter_puzzle():
    puzzle = _TestCounterPuzzle()
    registry.register(puzzle)
    try:
        yield puzzle
    finally:
        registry.unregister("test_counter")


def _start_full_room(
    mode: str = "3P", difficulty: str = "normal"
) -> tuple[GameSession, dict[str, PlayerParticipant]]:
    session, p1 = create_room("h1", "Alice", mode=mode, difficulty=difficulty)
    _, p2 = join_room(session.room_code, "p2", "Bob")
    _, p3 = join_room(session.room_code, "p3", "Carol")
    participants = {"hacker": p1, "analyst": p2, "agent": p3}

    claim_role(session, p1, "hacker")
    claim_role(session, p2, "analyst")
    claim_role(session, p3, "agent")
    set_ready(session, p1, True)
    set_ready(session, p2, True)
    set_ready(session, p3, True)

    if mode == "4P":
        _, p4 = join_room(session.room_code, "p4", "Dave")
        claim_role(session, p4, "coordinator")
        set_ready(session, p4, True)
        participants["coordinator"] = p4

    started = start_game(session, "h1")
    return started, participants


@pytest.mark.django_db
@pytest.mark.parametrize("mode", ["3P", "4P"])
def test_full_game_via_process_action_with_bot(mode: str) -> None:
    """Play a full 3P and 4P game through process_action using only role projections."""
    session, participants = _start_full_room(mode=mode, difficulty="normal")
    seq_counter = 1
    memory_4p: dict[str, Any] = {}

    while session.status == GameSession.Status.ACTIVE:
        if mode == "4P":
            from apps.game import environment

            now_dt = session.started_at
            projections = {
                role: projector.project(
                    session.world_state,
                    role,
                    version=session.version,
                    status=session.status,
                    started_at=session.started_at,
                )
                for role in ("hacker", "analyst", "agent", "coordinator")
            }
            now_ms = environment.dt_to_ms(now_dt) if now_dt else 0
            step = _competent_next_step(projections, memory_4p, now_ms, 600_000, "normal")
            assert step is not None
            batch = [step]
        else:
            projections = {
                role: projector.project(
                    session.world_state,
                    role,
                    version=session.version,
                    status=session.status,
                )
                for role in ("hacker", "analyst", "agent")
            }
            batch = next_bot_actions(projections)
            assert batch

        for step in batch:
            part = participants[step["role"]]
            res = process_action(
                session.id,
                part.id,
                step["action"],
                step["payload"],
                client_seq=seq_counter,
            )
            seq_counter += 1
            session.refresh_from_db()
            if res.outcome is not None:
                break

    assert session.status == GameSession.Status.WON
    assert session.version > 1

    # Contiguous event seq (1..N)
    events = list(GameEventLog.objects.filter(session=session).order_by("seq"))
    assert [e.seq for e in events] == list(range(1, len(events) + 1))

    # Judge view exposes solution; player projections do not
    judge_view = projector.project_judge(
        session.world_state, version=session.version, status=session.status
    )
    assert "answer" in json.dumps(judge_view)
    otp_answer = session.world_state["puzzles"]["otp"]["secrets"]["answer"]
    for role in participants:
        proj_obj = projector.project(
            session.world_state,
            role,
            version=session.version,
            status=session.status,
            started_at=session.started_at,
        )
        pview = json.dumps(proj_obj)
        assert otp_answer not in pview
        if mode == "4P":
            auth_code = session.world_state["secrets"]["auth_code"]
            if role != "coordinator":
                assert auth_code not in pview
            else:
                assert "ops_manual" not in proj_obj
                assert "env_thresholds" not in pview


@pytest.mark.django_db
def test_three_strikes_lose_game_and_reject_later_actions() -> None:
    """Three wrong actions lose on normal difficulty and block further actions."""
    session, participants = _start_full_room(mode="3P", difficulty="normal")
    agent = participants["agent"]
    wrong_otp = (
        "000000"
        if session.world_state["puzzles"]["otp"]["secrets"]["answer"] != "000000"
        else "111111"
    )

    for i in range(1, 4):
        res = process_action(
            session.id,
            agent.id,
            "enter_otp",
            {"code": wrong_otp},
            client_seq=i,
        )
        assert res.feedback == {"result": "rejected"}

    session.refresh_from_db()
    assert session.status == GameSession.Status.LOST

    with pytest.raises(ActionError) as exc_info:
        process_action(session.id, agent.id, "enter_otp", {"code": wrong_otp}, client_seq=99)
    assert exc_info.value.code == "game_not_active"


@pytest.mark.django_db(transaction=True)
def test_concurrent_actions_consistent_version_and_seq() -> None:
    """10 simultaneous actions leave contiguous event seq and consistent version/count."""
    session, participants = _start_full_room(mode="3P", difficulty="normal")
    puzzle = _TestCounterPuzzle()
    registry.register(puzzle)
    try:
        # Inject test-only puzzle into session world_state
        ws = copy.deepcopy(session.world_state)
        ws["puzzles"]["test_counter"] = puzzle.generate(random.Random(1), "3P", "normal")
        ws["progress"]["required"] = len(ws["puzzles"])
        session.world_state = ws
        session.save(update_fields=["world_state"])

        hacker = participants["hacker"]
        n_threads = 10
        barrier = threading.Barrier(n_threads)
        errors: list[Exception] = []

        def worker(idx: int) -> None:
            try:
                barrier.wait(timeout=5)
                process_action(session.id, hacker.id, "test_bump", {}, client_seq=100 + idx)
            except Exception as exc:
                errors.append(exc)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        assert not errors
        session.refresh_from_db()
        assert session.version == 1 + n_threads
        assert session.world_state["puzzles"]["test_counter"]["public"]["count"] == n_threads
        events = list(GameEventLog.objects.filter(session=session).order_by("seq"))
        assert [e.seq for e in events] == list(range(1, len(events) + 1))
    finally:
        registry.unregister("test_counter")


@pytest.mark.django_db(transaction=True)
async def test_game_consumer_plays_full_game_over_websocket() -> None:
    """Three communicators connect, receive isolated projections, bot plays, all get end."""
    c_hack, c_anl, c_agt = Client(), Client(), Client()

    r1 = await sync_to_async(c_hack.post)(
        "/room/create/",
        {"nickname": "Alice", "mode": "3P", "difficulty": "normal"},
    )
    room_code = r1["Location"].strip("/").split("/")[-1]
    await sync_to_async(c_anl.post)("/room/join/", {"room_code": room_code, "nickname": "Bob"})
    await sync_to_async(c_agt.post)("/room/join/", {"room_code": room_code, "nickname": "Carol"})

    await sync_to_async(c_hack.post)(
        f"/room/{room_code}/role/",
        data=json.dumps({"action": "claim", "role": "hacker"}),
        content_type="application/json",
    )
    await sync_to_async(c_anl.post)(
        f"/room/{room_code}/role/",
        data=json.dumps({"action": "claim", "role": "analyst"}),
        content_type="application/json",
    )
    await sync_to_async(c_agt.post)(
        f"/room/{room_code}/role/",
        data=json.dumps({"action": "claim", "role": "agent"}),
        content_type="application/json",
    )
    for cl in (c_hack, c_anl, c_agt):
        await sync_to_async(cl.post)(
            f"/room/{room_code}/ready/",
            data=json.dumps({"ready": True}),
            content_type="application/json",
        )
    await sync_to_async(c_hack.post)(f"/room/{room_code}/start/")

    async def connect_role(cl: Client) -> WebsocketCommunicator:
        sid = cl.cookies["sessionid"].value
        headers = WS_HEADERS + [(b"cookie", f"sessionid={sid}".encode("ascii"))]
        comm = WebsocketCommunicator(application, f"/ws/game/{room_code}/", headers=headers)
        ok, _ = await comm.connect()
        assert ok
        return comm

    ws_hack = await connect_role(c_hack)
    ws_anl = await connect_role(c_anl)
    ws_agt = await connect_role(c_agt)

    async def recv_initial(ws: WebsocketCommunicator) -> dict[str, Any]:
        st = await ws.receive_json_from()
        assert st["type"] == "state"
        assert "duration_ms" in st["state"]["timing"]
        clk = await ws.receive_json_from()
        assert clk["type"] == "clock"
        pres = await ws.receive_json_from()
        assert pres["type"] == "presence"
        return st["state"]

    proj_hack = await recv_initial(ws_hack)
    proj_anl = await recv_initial(ws_anl)
    proj_agt = await recv_initial(ws_agt)

    assert proj_hack["role"] == "hacker"
    assert proj_anl["role"] == "analyst"
    assert proj_agt["role"] == "agent"
    assert proj_hack["private"] != proj_anl["private"] != proj_agt["private"]

    # Play through WebSocket with projection-only bot
    sockets = {"hacker": ws_hack, "analyst": ws_anl, "agent": ws_agt}
    projections = {"hacker": proj_hack, "analyst": proj_anl, "agent": proj_agt}
    seq = 1
    ended = False

    while not ended:
        actions = next_bot_actions(projections)
        assert actions
        for step in actions:
            sender_ws = sockets[step["role"]]
            await sender_ws.send_json_to(
                {
                    "type": "action",
                    "action": step["action"],
                    "payload": step["payload"],
                    "client_seq": seq,
                }
            )
            seq += 1

            # Drain ack on sender (skip any intermediate presence broadcasts)
            while True:
                msg = await sender_ws.receive_json_from()
                if msg["type"] == "ack":
                    break

            for r_name, ws in sockets.items():
                while True:
                    msg = await ws.receive_json_from()
                    if msg["type"] == "state":
                        projections[r_name] = msg["state"]
                    elif msg["type"] == "presence":
                        continue
                    elif msg["type"] == "event":
                        # Verify diag serial output never appears in team-visible events
                        if msg["kind"] == "terminal_cmd":
                            assert msg["feedback"] == {}
                        break
                if (
                    projections[r_name]["progress"]["solved"]
                    >= projections[r_name]["progress"]["required"]
                ):
                    while True:
                        end_msg = await ws.receive_json_from()
                        if end_msg["type"] == "end":
                            assert end_msg["result"] == "WON"
                            ended = True
                            break

            if ended:
                break

    await ws_hack.disconnect()
    await ws_anl.disconnect()
    await ws_agt.disconnect()
