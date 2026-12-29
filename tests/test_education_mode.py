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
    from apps.game.sequence import build_schedule

    assert build_schedule(3) == ["quiz:0", "wires", "quiz:1", "otp", "quiz:2"]
    assert build_schedule(5) == ["quiz:0", "quiz:1", "wires", "quiz:2", "quiz:3", "otp", "quiz:4"]
    assert build_schedule(7) == [
        "quiz:0",
        "quiz:1",
        "quiz:2",
        "wires",
        "quiz:3",
        "quiz:4",
        "quiz:5",
        "otp",
        "quiz:6",
    ]
    assert started.world_state["progress"]["required"] == 5
    assert started.world_state["sequence"]["schedule"] == [
        "quiz:0",
        "wires",
        "quiz:1",
        "otp",
        "quiz:2",
    ]
    assert "quiz" in started.world_state["puzzles"]
    assert "wires" in started.world_state["puzzles"]
    assert "otp" in started.world_state["puzzles"]
    assert started.theme_pack["serial_label"] == "DEVICE ID"
    assert started.world_state["skin"]["topic"] == "Networking"

    # cut_wire is locked until 'wires' step is active
    with pytest.raises(ActionError) as exc_lock:
        process_action(started.id, p3.id, "cut_wire", {"wire_id": 1})
    assert exc_lock.value.code == "module_locked"

    # quiz:0 is immediately active; check strict projector role isolation (clue locked until hint!)
    analyst_view = projector.project(started.world_state, "analyst")["puzzles"]["quiz"]
    hacker_view = projector.project(started.world_state, "hacker")["puzzles"]["quiz"]
    agent_view = projector.project(started.world_state, "agent")["puzzles"]["quiz"]

    assert (
        "question" in analyst_view and "clue" not in analyst_view and "options" not in analyst_view
    )
    assert (
        hacker_view["clue"] is None
        and "question" not in hacker_view
        and "options" not in hacker_view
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

    # Step through full sequence: quiz:0 -> wires -> quiz:1 -> otp -> quiz:2 -> WON
    from apps.game.puzzles.quiz import QuizPuzzle

    quiz_plugin = QuizPuzzle()
    role_map = {"hacker": host.id, "analyst": p2.id, "agent": p3.id}
    quiz_steps = list(quiz_plugin.solve(started.world_state["puzzles"]["quiz"]))
    q_idx = 0
    while True:
        started.refresh_from_db()
        if started.status != GameSession.Status.ACTIVE:
            break
        cur = (
            started.world_state["sequence"]["active_item"]
            if "active_item" in started.world_state["sequence"]
            else None
        )
        if cur is None:
            sched = started.world_state["sequence"]["schedule"]
            idx = int(started.world_state["sequence"]["index"])
            cur = sched[idx] if idx < len(sched) else None
        if cur == "wires":
            res_diag = process_action(started.id, host.id, "terminal_cmd", {"cmd": "diag"})
            assert res_diag.feedback["serial"]
            sol_wire = started.world_state["puzzles"]["wires"]["secrets"]["solution"]
            res_wire = process_action(started.id, p3.id, "cut_wire", {"wire_id": sol_wire})
            assert res_wire.feedback["result"] == "disarmed"
        elif cur == "otp":
            res_scan = process_action(started.id, host.id, "terminal_cmd", {"cmd": "scan"})
            assert res_scan.feedback["header"]
            sol_otp = started.world_state["puzzles"]["otp"]["secrets"]["answer"]
            res_otp = process_action(started.id, p3.id, "enter_otp", {"code": sol_otp})
            assert res_otp.feedback["result"] == "accepted"
        else:
            action_step = quiz_steps[q_idx]
            q_idx += 1
            res_ok = process_action(
                started.id,
                role_map[action_step["role"]],
                action_step["action"],
                action_step["payload"],
            )
            assert res_ok.feedback["result"] == "correct"

    started.refresh_from_db()
    assert started.world_state["puzzles"]["quiz"]["status"] == "solved"
    assert started.status == GameSession.Status.WON
    assert started.world_state["puzzles"]["quiz"]["knowledge_score"] >= 400
    assert len(started.world_state["puzzles"]["quiz"]["concept_cards"]) == 3

    bundle = get_replay_bundle(started)
    assert bundle["integrity"]["head_hash"]
    assert bundle["integrity"]["chain"] == "verified"
    assert bundle["integrity"]["replay"] == "verified"
    assert bundle["integrity"]["final_state"] == "match"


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


@pytest.mark.django_db
def test_round_banks_all_topics_formats_and_anti_leak() -> None:
    """All 5 preset round banks pass schema validation across formats 2..6 and tiers 1..3."""
    from apps.game.education_bank import PRESET_TOPIC_IDS
    from apps.game.education_rounds import ROUND_FORMATS, load_round_bank, validate_round_card

    for tid in PRESET_TOPIC_IDS:
        bank = load_round_bank(tid)
        cards = bank.get("cards", [])
        assert len(cards) == 30, f"{tid} expected 30 multi-format cards, got {len(cards)}"
        by_fmt = {}
        for c in cards:
            ok, reason = validate_round_card(c)
            assert ok, f"{tid}/{c.get('id')}: {reason}"
            by_fmt[c["format"]] = by_fmt.get(c["format"], 0) + 1
        for fmt in ROUND_FORMATS[1:]:
            assert by_fmt.get(fmt) == 6, f"{tid} format {fmt} count: {by_fmt.get(fmt)}"


@pytest.mark.django_db
def test_atlas_seven_round_multi_format_mechanics_and_replay() -> None:
    """Exercise 7-round 4P Expedition: all 6 formats, hint ladder, sync bonus, time bank, and replay."""
    from apps.game.puzzles.quiz import QuizPuzzle

    sess, host = create_room(
        "host-atlas-7",
        "Alice",
        mode="4P",
        difficulty="easy",
        mission={"type": "education", "topic": "Cybersecurity", "rounds": 7},
    )
    _, p2 = join_room(sess.room_code, "p2-atlas-7", "Bob")
    _, p3 = join_room(sess.room_code, "p3-atlas-7", "Carol")
    _, p4 = join_room(sess.room_code, "p4-atlas-7", "Dave")
    for p, r in ((host, "hacker"), (p2, "analyst"), (p3, "agent"), (p4, "coordinator")):
        claim_role(sess, p, r)
        set_ready(sess, p, True)

    started = start_game(sess, "host-atlas-7")
    qs = started.world_state["puzzles"]["quiz"]["secrets"]["questions"]
    fmts = [c["format"] for c in qs]
    assert fmts[0] == "split_question"
    assert fmts[1] == "half_truth"
    assert len(set(fmts)) == 6
    for i in range(len(fmts) - 1):
        assert fmts[i] != fmts[i + 1]

    # Strict role projection separation for every single round format
    for r_idx, card in enumerate(qs):
        started.world_state["puzzles"]["quiz"]["current_round"] = r_idx
        a_view = projector.project(started.world_state, "analyst")["puzzles"]["quiz"]
        h_view = projector.project(started.world_state, "hacker")["puzzles"]["quiz"]
        ag_view = projector.project(started.world_state, "agent")["puzzles"]["quiz"]
        co_view = projector.project(started.world_state, "coordinator")["puzzles"]["quiz"]

        assert "answer" not in a_view and "answer_index" not in a_view
        assert "answer" not in h_view and "answer_index" not in h_view
        assert "answer" not in ag_view and "answer_index" not in ag_view
        assert (
            "question" not in co_view and "options" not in co_view and "hacker_data" not in co_view
        )

        if card["format"] == "half_truth":
            assert a_view["analyst_data"]["claim_1"] == card["analyst"]["claim_1"]
            assert h_view["hacker_data"]["claim_2"] == card["hacker"]["claim_2"]
            assert "claim_2" not in a_view["analyst_data"]
            assert "claim_1" not in h_view["hacker_data"]
            assert "claim_1" not in ag_view["agent_data"]
        elif card["format"] == "decode_term":
            assert a_view["analyst_data"]["definition"] == card["analyst"]["definition"]
            assert "ciphertext" in h_view["hacker_data"] and "shift" in h_view["hacker_data"]
            assert "ciphertext" not in ag_view["agent_data"]
        elif card["format"] == "order_chain":
            assert "first_step" in h_view["hacker_data"] and "last_step" in h_view["hacker_data"]
            assert len(ag_view["agent_data"]["steps"]) == 4

    started.refresh_from_db()

    # Beat ready + Hint Ladder L1 & L2 on round 0
    res_beat = process_action(started.id, p3.id, "round_interact", {"kind": "ready_beat"})
    assert res_beat.feedback["beat"] == "play"
    res_h1 = process_action(started.id, host.id, "terminal_cmd", {"cmd": "hint", "level": 1})
    assert res_h1.feedback["level"] == 1
    res_h2 = process_action(started.id, host.id, "terminal_cmd", {"cmd": "hint", "level": 2})
    assert res_h2.feedback["level"] == 2
    started.refresh_from_db()
    assert len(started.world_state["puzzles"]["quiz"]["eliminated_options"]) >= 1

    # Coordinator Time Bank (+10s)
    res_tb = process_action(started.id, p4.id, "time_bank", {})
    assert res_tb.feedback["bonus_s"] == 10

    # Double Down on Gate 0 -> 200 pts
    res_dd = process_action(started.id, p3.id, "round_interact", {"kind": "double_down"})
    assert res_dd.feedback["double_down"] is True

    # Play through all 9 steps (7 quiz gates + wires + 4P auth/otp), exercising order_chain, match_pairs & sync_bonus
    quiz_plugin = QuizPuzzle()
    quiz_steps = list(quiz_plugin.solve(started.world_state["puzzles"]["quiz"]))
    q_idx = 0
    sync_claimed = False
    while True:
        started.refresh_from_db()
        if started.status != GameSession.Status.ACTIVE:
            break
        sched = started.world_state["sequence"]["schedule"]
        idx = int(started.world_state["sequence"]["index"])
        cur = sched[idx]
        if cur == "wires":
            sol_wire = started.world_state["puzzles"]["wires"]["secrets"]["solution"]
            res_w = process_action(started.id, p3.id, "cut_wire", {"wire_id": sol_wire})
            assert res_w.feedback["result"] == "disarmed"
            continue
        if cur == "otp":
            process_action(started.id, p4.id, "set_power", {"comms": 20})
            auth_code = started.world_state["secrets"]["auth_code"]
            res_a = process_action(started.id, p3.id, "enter_auth", {"code": auth_code})
            assert res_a.feedback["result"] == "accepted"
            sol_otp = started.world_state["puzzles"]["otp"]["secrets"]["answer"]
            res_o = process_action(started.id, p3.id, "enter_otp", {"code": sol_otp})
            assert res_o.feedback["result"] == "accepted"
            continue

        action_step = quiz_steps[q_idx]
        cur_card = started.world_state["puzzles"]["quiz"]["secrets"]["questions"][q_idx]
        q_idx += 1
        if cur_card["format"] == "order_chain":
            chk = process_action(
                started.id,
                p3.id,
                "round_interact",
                {"kind": "check_order", "order": cur_card["answer"]},
            )
            assert chk.feedback["right_count"] == 4
        elif cur_card["format"] == "match_pairs":
            lp = process_action(
                started.id,
                p3.id,
                "round_interact",
                {"kind": "link_pair", "def_idx": 0, "term_idx": int(cur_card["answer"][0])},
            )
            assert lp.feedback["result"] == "pair_locked"

        res = process_action(started.id, p3.id, action_step["action"], action_step["payload"])
        assert res.feedback["result"] == "correct"
        if res.feedback.get("sync_bonus_available") and not sync_claimed:
            sb = process_action(started.id, p3.id, "sync_bonus", {"choice": "time"})
            assert sb.feedback["bonus_s"] == 10
            sync_claimed = True

    assert sync_claimed is True
    started.refresh_from_db()
    assert started.status == GameSession.Status.WON
    quiz_done = started.world_state["puzzles"]["quiz"]
    assert quiz_done["knowledge_score"] >= 900
    assert len(quiz_done["concept_cards"]) == 7
    assert quiz_done["last_reveal"] is not None

    bundle = get_replay_bundle(started)
    assert bundle["integrity"]["chain"] == "verified"
    assert bundle["integrity"]["replay"] == "verified"
    assert bundle["integrity"]["final_state"] == "match"


@pytest.mark.django_db
def test_relaxed_classroom_mode_and_custom_topic_expedition() -> None:
    """Relaxed mode doubles expedition time, removes hint penalty, and plays custom topics cleanly."""
    from apps.game.puzzles.quiz import QuizPuzzle

    sess, host = create_room(
        "host-relaxed",
        "Teacher",
        mode="3P",
        difficulty="normal",
        mission={
            "type": "education",
            "topic": "Quantum Mechanics",
            "rounds": 3,
            "relaxed": True,
        },
    )
    _, p2 = join_room(sess.room_code, "p2-relax", "Maya")
    _, p3 = join_room(sess.room_code, "p3-relax", "Leo")
    for p, r in ((host, "hacker"), (p2, "analyst"), (p3, "agent")):
        claim_role(sess, p, r)
        set_ready(sess, p, True)

    started = start_game(sess, "host-relaxed")
    assert started.world_state["puzzles"]["quiz"]["relaxed"] is True
    assert started.world_state["education_meta"]["hint_cost_s"] == 0
    total_s = int((started.expires_at - started.started_at).total_seconds())
    assert total_s == 360  # 3 rounds * 60s * 2x relaxed multiplier

    res_h = process_action(started.id, host.id, "terminal_cmd", {"cmd": "hint", "level": 1})
    assert res_h.feedback["hint_cost_s"] == 0

    quiz_plugin = QuizPuzzle()
    quiz_steps = list(quiz_plugin.solve(started.world_state["puzzles"]["quiz"]))
    q_idx = 0
    while True:
        started.refresh_from_db()
        if started.status != GameSession.Status.ACTIVE:
            break
        sched = started.world_state["sequence"]["schedule"]
        idx = int(started.world_state["sequence"]["index"])
        cur = sched[idx]
        if cur == "wires":
            sol_wire = started.world_state["puzzles"]["wires"]["secrets"]["solution"]
            assert (
                process_action(started.id, p3.id, "cut_wire", {"wire_id": sol_wire}).feedback[
                    "result"
                ]
                == "disarmed"
            )
        elif cur == "otp":
            sol_otp = started.world_state["puzzles"]["otp"]["secrets"]["answer"]
            assert (
                process_action(started.id, p3.id, "enter_otp", {"code": sol_otp}).feedback["result"]
                == "accepted"
            )
        else:
            step = quiz_steps[q_idx]
            q_idx += 1
            res = process_action(started.id, p3.id, step["action"], step["payload"])
            assert res.feedback["result"] == "correct"

    started.refresh_from_db()
    assert started.status == GameSession.Status.WON
    bundle = get_replay_bundle(started)
    assert bundle["integrity"]["chain"] == "verified"
    assert bundle["integrity"]["replay"] == "verified"
    assert bundle["integrity"]["final_state"] == "match"
