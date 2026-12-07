"""Tests for Education Mode question bank, QuizPuzzle isolation, gameplay, and replay."""

import pytest

from apps.game import projector, rules
from apps.game.education_bank import PRESET_BANKS, generate_questions
from apps.game.models import GameSession
from apps.game.pipeline import ActionError, process_action
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game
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
    assert started.world_state["progress"]["required"] == 3
    assert started.world_state["sequence"]["schedule"] == [
        "quiz:0",
        "quiz:1",
        "quiz:2",
    ]
    assert "quiz" in started.world_state["puzzles"]
    assert "wires" not in started.world_state["puzzles"]
    assert "otp" not in started.world_state["puzzles"]
    assert started.theme_pack["serial_label"] == "DEVICE ID"

    # diag is blocked in Education Mode (Classic Bomb Defusal only)
    with pytest.raises(ActionError) as exc_diag:
        process_action(started.id, host.id, "terminal_cmd", {"cmd": "diag"})
    assert exc_diag.value.code == "not_allowed"

    # quiz:0 is immediately active; check strict projector role isolation (clue locked until hint!)
    analyst_view = projector.project(started.world_state, "analyst")["puzzles"]["quiz"]
    hacker_view = projector.project(started.world_state, "hacker")["puzzles"]["quiz"]
    agent_view = projector.project(started.world_state, "agent")["puzzles"]["quiz"]

    assert (
        "question" in analyst_view and "clue" not in analyst_view and "options" not in analyst_view
    )
    assert (
        hacker_view["clue"] is None and "question" not in hacker_view and "options" not in hacker_view
    )
    assert "options" in agent_view and "question" not in agent_view and "clue" not in agent_view
    assert "answer_index" not in analyst_view
    assert "answer_index" not in hacker_view
    assert "answer_index" not in agent_view

    # Hacker runs `hint` -> reveals clue and deducts 10s from expires_at
    prev_exp = started.expires_at
    res_hint = process_action(started.id, host.id, "terminal_cmd", {"cmd": "hint"})
    assert res_hint.feedback["clue"]
    assert res_hint.feedback["hint_cost_s"] == 10
    started.refresh_from_db()
    assert started.expires_at < prev_exp
    assert projector.project(started.world_state, "hacker")["puzzles"]["quiz"]["clue"] is not None

    # Wrong answer increments strikes on normal difficulty
    questions = started.world_state["puzzles"]["quiz"]["secrets"]["questions"]
    wrong_choice = (questions[0]["a"] + 1) % 4
    res_wrong = process_action(started.id, p3.id, "answer_quiz", {"choice": wrong_choice})
    assert res_wrong.feedback["result"] == "wrong"
    started.refresh_from_db()
    assert started.world_state["strikes"] == 1

    # Solve all 3 quiz rounds -> WON
    for q in questions:
        res_ok = process_action(started.id, p3.id, "answer_quiz", {"choice": q["a"]})
        assert res_ok.feedback["result"] == "correct"

    started.refresh_from_db()
    assert started.world_state["puzzles"]["quiz"]["status"] == "solved"
    assert started.status == GameSession.Status.WON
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


@pytest.mark.django_db
def test_education_4p_mode_projection_and_multiplayer_lobby() -> None:
    """Education Mode supports 4P: 4 real players claim roles, start, and Coordinator sees quiz progress."""
    sess, host = create_room(
        "host-edu-4p-mp",
        "Alice",
        mode="4P",
        difficulty="normal",
        mission={"type": "education", "topic": "Cybersecurity", "rounds": 3},
    )
    _, p2 = join_room(sess.room_code, "p2-edu-4p", "Bob")
    _, p3 = join_room(sess.room_code, "p3-edu-4p", "Carol")
    _, p4 = join_room(sess.room_code, "p4-edu-4p", "Dave")
    for p, r in ((host, "hacker"), (p2, "analyst"), (p3, "agent"), (p4, "coordinator")):
        claim_role(sess, p, r)
        set_ready(sess, p, True)

    started = start_game(sess, "host-edu-4p-mp")
    assert started.mode == GameSession.Mode.FOUR_PLAYER
    assert started.participants.count() == 4

    coord_proj = projector.project(started.world_state, "coordinator", version=started.version)
    coord_quiz = coord_proj["puzzles"]["quiz"]
    assert coord_quiz["topic"] == "Cybersecurity"
    assert coord_quiz["rounds"] == 3
    assert "question" not in coord_quiz
    assert "clue" not in coord_quiz
    assert "options" not in coord_quiz


@pytest.mark.django_db
def test_preset_banks_v2_schema_and_anti_leak() -> None:
    """All 5 preset banks have >=30 questions (10/tier), valid theme packs, and zero leaks."""
    from apps.game.education_bank import (
        PRESET_TOPIC_IDS,
        load_bank,
        select_tier_counts,
        validate_question,
        validate_theme_pack,
    )

    for tid in PRESET_TOPIC_IDS:
        bank = load_bank(tid)
        assert validate_theme_pack(bank.get("theme_pack")), f"Invalid theme pack for {tid}"
        qs = bank.get("questions", [])
        assert len(qs) >= 30, f"{tid} has {len(qs)} < 30 questions"
        tier_counts = {1: 0, 2: 0, 3: 0}
        stems = set()
        for q in qs:
            ok, reason = validate_question(q)
            assert ok, f"{tid}/{q.get('id')}: {reason}"
            stems.add(q["stem"].strip().lower())
            tier_counts[int(q["difficulty"])] += 1
        assert len(stems) == len(qs), f"Duplicate stem in {tid}"
        assert all(c >= 10 for c in tier_counts.values()), f"{tid} tier counts: {tier_counts}"

    assert select_tier_counts(5, "easy") == (3, 2, 0)
    assert select_tier_counts(5, "normal") == (1, 3, 1)
    assert select_tier_counts(5, "hard") == (0, 2, 3)


@pytest.mark.django_db
def test_education_4p_review_token_and_easy_free_retry() -> None:
    """4P Coordinator review_token eliminates a wrong option; Easy gives 1 free retry."""
    sess, host = create_room(
        "host-edu-4p-rev",
        "Alice",
        mode="4P",
        difficulty="easy",
        mission={"type": "education", "topic": "Biology", "rounds": 3},
    )
    _, p2 = join_room(sess.room_code, "p2-rev", "Bob")
    _, p3 = join_room(sess.room_code, "p3-rev", "Carol")
    _, p4 = join_room(sess.room_code, "p4-rev", "Dave")
    for p, r in ((host, "hacker"), (p2, "analyst"), (p3, "agent"), (p4, "coordinator")):
        claim_role(sess, p, r)
        set_ready(sess, p, True)

    started = start_game(sess, "host-edu-4p-rev")

    # Coordinator spends 1 review token during quiz:0 (immediately active)
    res_rev = process_action(started.id, p4.id, "review_token", {})
    assert res_rev.feedback["result"] == "review_used"
    assert res_rev.feedback["review_tokens_left"] == 1

    # Easy difficulty: first wrong answer is a free retry (0 strikes)
    started.refresh_from_db()
    q0 = started.world_state["puzzles"]["quiz"]["secrets"]["questions"][0]
    eliminated = set(started.world_state["puzzles"]["quiz"]["eliminated_options"])
    wrong_choice = next(i for i in range(4) if i != q0["a"] and i not in eliminated)
    res_retry = process_action(started.id, p3.id, "answer_quiz", {"choice": wrong_choice})
    assert res_retry.feedback["result"] == "retry"
    started.refresh_from_db()
    assert started.world_state["strikes"] == 0
