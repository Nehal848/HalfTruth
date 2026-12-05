"""Tests for Education Mode question bank, QuizPuzzle isolation, gameplay, and replay."""

import pytest

from apps.game import projector, rules
from apps.game.education_bank import PRESET_BANKS, generate_questions
from apps.game.models import GameSession
from apps.game.pipeline import ActionError, process_action
from apps.game.puzzles import registry
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game
from apps.replay.engine import verify_replay
from apps.replay.services import get_replay_bundle


def test_preset_and_custom_question_generation() -> None:
    """All 5 preset topics and custom topics return exact round counts deterministically."""
    for topic in PRESET_BANKS:
        for rounds in (3, 5, 7):
            qs = generate_questions(topic, rounds, seed=42)
            assert len(qs) == rounds
            for q in qs:
                assert isinstance(q["q"], str) and q["q"]
                assert isinstance(q["c"], str) and q["c"]
                assert isinstance(q["o"], list) and len(q["o"]) == 4
                assert 0 <= q["a"] <= 3

    custom1 = generate_questions("Quantum Computing", 5, seed=99)
    custom2 = generate_questions("Quantum Computing", 5, seed=99)
    assert custom1 == custom2
    assert len(custom1) == 5
    assert "Quantum Computing" in custom1[0]["q"]


@pytest.mark.django_db
def test_education_quiz_role_isolation_gameplay_and_replay() -> None:
    """Verify role isolation, wrong-answer strike, 3-module win, and replay verification."""
    sess, host = create_room(
        "host-edu-1",
        "Alice",
        mode=GameSession.Mode.THREE_PLAYER,
        difficulty=GameSession.Difficulty.NORMAL,
        mission={"type": "education", "topic": "Networking", "rounds": 3},
    )
    _, p2 = join_room(sess.room_code, "p2-edu", "Bob")
    _, p3 = join_room(sess.room_code, "p3-edu", "Carol")

    claim_role(sess, host, "hacker")
    claim_role(sess, p2, "analyst")
    claim_role(sess, p3, "agent")
    set_ready(sess, host, True)
    set_ready(sess, p2, True)
    set_ready(sess, p3, True)

    started = start_game(sess, "host-edu-1")
    assert started.progress_required if hasattr(started, "progress_required") else True
    assert started.world_state["progress"]["required"] == 3
    assert "quiz" in started.world_state["puzzles"]

    # Check strict projector role isolation
    analyst_view = projector.project(started.world_state, "analyst")["puzzles"]["quiz"]
    hacker_view = projector.project(started.world_state, "hacker")["puzzles"]["quiz"]
    agent_view = projector.project(started.world_state, "agent")["puzzles"]["quiz"]

    assert (
        "question" in analyst_view and "clue" not in analyst_view and "options" not in analyst_view
    )
    assert "clue" in hacker_view and "question" not in hacker_view and "options" not in hacker_view
    assert "options" in agent_view and "question" not in agent_view and "clue" not in agent_view
    assert "answer_index" not in analyst_view
    assert "answer_index" not in hacker_view
    assert "answer_index" not in agent_view

    # Wrong answer increments strikes
    questions = started.world_state["puzzles"]["quiz"]["secrets"]["questions"]
    wrong_choice = (questions[0]["a"] + 1) % 4
    res_wrong = process_action(started.id, p3.id, "answer_quiz", {"choice": wrong_choice})
    assert res_wrong.feedback["result"] == "wrong"
    started.refresh_from_db()
    assert started.world_state["strikes"] == 1

    # Solve all 3 quiz rounds
    for q in questions:
        res_ok = process_action(started.id, p3.id, "answer_quiz", {"choice": q["a"]})
        assert res_ok.feedback["result"] == "correct"

    started.refresh_from_db()
    assert started.world_state["puzzles"]["quiz"]["status"] == "solved"

    # Solve wires & otp to win
    for pkey in ("wires", "otp"):
        puzzle = registry.get(pkey)
        assert puzzle is not None
        for step in puzzle.solve(started.world_state["puzzles"][pkey]):
            actor = {"hacker": host, "analyst": p2, "agent": p3}[step["role"]]
            process_action(started.id, actor.id, step["action"], step["payload"])
            started.refresh_from_db()

    assert started.status == GameSession.Status.WON
    report = verify_replay(started, list(started.events.order_by("seq")))
    assert not report.problems, report.problems
    bundle = get_replay_bundle(started)
    assert bundle["integrity"]["head_hash"]


@pytest.mark.django_db
def test_mission_and_session_views_and_education_room_create(client) -> None:
    """Verify /mission/, /session/, and POST /room/create/ persist Education mission config."""
    assert client.get("/mission/").status_code == 200
    assert client.get("/session/").status_code == 200

    resp = client.post(
        "/room/create/",
        {
            "nickname": "Alice",
            "mode": "3P",
            "difficulty": "normal",
            "mission_type": "education",
            "mission_topic": "Cybersecurity",
            "mission_rounds": "7",
        },
    )
    assert resp.status_code == 302
    code = resp["Location"].rstrip("/").split("/")[-1]
    sess = GameSession.objects.get(room_code=code)
    assert sess.world_state["mission"] == {
        "type": "education",
        "topic": "Cybersecurity",
        "rounds": 7,
    }


@pytest.mark.django_db
def test_quiz_invalid_payloads_and_role_restrictions() -> None:
    """Verify non-agent roles and malformed answer_quiz payloads are rejected."""
    sess, host = create_room(
        "host-edu-edge",
        "Alice",
        mission={"type": "education", "topic": "Python", "rounds": 3},
    )
    _, p2 = join_room(sess.room_code, "p2-edu-edge", "Bob")
    _, p3 = join_room(sess.room_code, "p3-edu-edge", "Carol")
    claim_role(sess, host, "hacker")
    claim_role(sess, p2, "analyst")
    claim_role(sess, p3, "agent")
    set_ready(sess, host, True)
    set_ready(sess, p2, True)
    set_ready(sess, p3, True)
    started = start_game(sess, "host-edu-edge")

    with pytest.raises(ActionError) as exc_role:
        process_action(started.id, host.id, "answer_quiz", {"choice": 0})
    assert exc_role.value.code == "not_allowed"

    for bad_choice in (-1, 4, True, "0"):
        with pytest.raises(ActionError) as exc_bad:
            process_action(started.id, p3.id, "answer_quiz", {"choice": bad_choice})
        assert exc_bad.value.code == "invalid_payload"


@pytest.mark.django_db
def test_classic_room_rejects_answer_quiz() -> None:
    """Classic rooms do not enable the quiz puzzle and reject answer_quiz."""
    sess, host = create_room("host-cls-1", "Alice")
    _, p2 = join_room(sess.room_code, "p2-cls", "Bob")
    _, p3 = join_room(sess.room_code, "p3-cls", "Carol")
    claim_role(sess, host, "hacker")
    claim_role(sess, p2, "analyst")
    claim_role(sess, p3, "agent")
    set_ready(sess, host, True)
    set_ready(sess, p2, True)
    set_ready(sess, p3, True)

    started = start_game(sess, "host-cls-1")
    assert "quiz" not in started.world_state["puzzles"]
    assert started.world_state["progress"]["required"] == 2
    with pytest.raises(ActionError) as exc_info:
        process_action(started.id, p3.id, "answer_quiz", {"choice": 0})
    assert exc_info.value.code == "not_allowed"
    assert rules.check_outcome(started.world_state) is None
