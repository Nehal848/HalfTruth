"""Comprehensive tests for MISSION: SYSTEM RESCUE (Shared Challenge Engine, security, replay)."""

import json
import random

import pytest
from django.test import Client

from apps.game.broadcast import build_answer_key
from apps.game.models import GameSession
from apps.game.pipeline import ActionError, process_action
from apps.game.projector import project, project_judge
from apps.game.rescue.bank import load_subject_challenges
from apps.game.rescue.registry import ChallengeRegistry
from apps.game.rescue.schemas import SUBJECT_IDS
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game
from apps.replay.engine import verify_replay

_FORBIDDEN_LEAK_KEYS = (
    "validation_rules",
    "expected_edges",
    "expected_mapping",
    "expected_order",
    "expected_output",
    "expected_fix_id",
    "expected_bug_line",
    "expected_selected",
    "expected_action",
    "expected_cipher",
    "secrets",
)


def _setup_rescue_match(
    *,
    subject: str = "mixed",
    rounds: int = 5,
    mode: str = "3P",
    difficulty: str = "normal",
):
    c_host = Client()
    c_host.get("/")
    sess, p_hacker = create_room(
        host_session_key=c_host.session.session_key,
        nickname="OpsLead",
        mode=mode,
        difficulty=difficulty,
        mission={"type": "system_rescue", "subject": subject, "rounds": rounds},
    )
    claim_role(sess, p_hacker, "hacker")
    set_ready(sess, p_hacker, True)

    roles_needed = ["analyst", "agent"] + (["coordinator"] if mode == "4P" else [])
    parts = {"hacker": p_hacker}
    clients = {"hacker": c_host}
    for r in roles_needed:
        cl = Client()
        cl.get("/")
        _, p = join_room(sess.room_code, cl.session.session_key, nickname=f"P-{r}")
        claim_role(sess, p, r)
        set_ready(sess, p, True)
        parts[r] = p
        clients[r] = cl

    started = start_game(sess, c_host.session.session_key)
    return started, parts, clients


def _build_valid_payload_for_challenge(ch: dict) -> dict:
    ctype = ch["challenge_type"]
    rules = ch["validation_rules"]
    if ctype == "topology_connect":
        return {
            "edges": rules.get("expected_edges", []),
            "assignments": rules.get("expected_assignments", {}),
        }
    if ctype == "evidence_board":
        return {
            "selected_ids": rules.get("expected_selected", []),
            "action_id": rules.get("expected_action", ""),
        }
    if ctype == "code_repair":
        rmode = rules.get("repair_mode", "fix_and_output")
        if rmode == "reorder_lines":
            return {"line_order": rules.get("expected_order", [])}
        if rmode == "predict_output":
            return {
                "bug_line": rules.get("expected_bug_line"),
                "output_text": rules.get("expected_output", ""),
            }
        return {
            "bug_line": rules.get("expected_bug_line"),
            "fix_id": rules.get("expected_fix_id", ""),
        }
    if ctype == "diagram_hotspot":
        return {"mapping": rules.get("expected_mapping", {})}
    if ctype == "sequence_arrange":
        return {
            "order": rules.get("expected_order", []),
            "cipher_text": rules.get("expected_cipher", ""),
        }
    return {}


def test_all_five_subject_banks_and_mixed_selection() -> None:
    for sid in SUBJECT_IDS:
        challenges = load_subject_challenges(sid)
        assert len(challenges) >= 7
        for ch in challenges:
            pub = json.dumps(ch.to_public_dict())
            for bad in _FORBIDDEN_LEAK_KEYS:
                assert bad not in pub

    mixed = ChallengeRegistry.select_challenges("mixed", 5, "normal", random.Random(42))
    assert len(mixed) == 5
    assert len({c["subject"] for c in mixed}) == 5


@pytest.mark.django_db
def test_system_rescue_role_isolation_and_judge_view() -> None:
    sess, _, _ = _setup_rescue_match(subject="networking", rounds=3, mode="4P", difficulty="easy")
    assert sess.mission_type == GameSession.MissionType.SYSTEM_RESCUE
    # 12-minute unified server timer (720s)
    assert int((sess.expires_at - sess.started_at).total_seconds()) == 720

    for role in ("hacker", "analyst", "agent", "coordinator"):
        view = project(sess.world_state, role)
        serialized = json.dumps(view)
        for bad in _FORBIDDEN_LEAK_KEYS:
            assert bad not in serialized, f"Leaked '{bad}' in {role} projection"

        rescue_v = view["puzzles"]["rescue"]
        if role == "hacker":
            assert "commands" in rescue_v["role_data"]
            assert "rules" not in rescue_v["role_data"]
            assert "workspace" not in rescue_v
        elif role == "analyst":
            assert "rules" in rescue_v["role_data"]
            assert "commands" not in rescue_v["role_data"]
            assert "workspace" not in rescue_v
        elif role == "agent":
            assert "workspace" in rescue_v
            assert "commands" not in rescue_v["role_data"]
            assert "rules" not in rescue_v["role_data"]
        elif role == "coordinator":
            assert "commands" not in rescue_v["role_data"]
            assert "rules" not in rescue_v["role_data"]
            assert "workspace" not in rescue_v

    judge_view = project_judge(sess.world_state)
    assert "validation_rules" in json.dumps(judge_view)
    key = build_answer_key(sess.world_state)
    assert "rescue" in key


@pytest.mark.django_db
def test_system_rescue_gameplay_permissions_hints_and_replay() -> None:
    sess, parts, clients = _setup_rescue_match(
        subject="mixed", rounds=5, mode="3P", difficulty="normal"
    )
    # 12-minute unified server timer (720s)
    assert int((sess.expires_at - sess.started_at).total_seconds()) == 720

    # Role permission enforcement & 3P rejection of 4P support
    with pytest.raises(ActionError) as exc_role:
        process_action(sess.id, parts["analyst"].id, "rescue_submit", {}, 1)
    assert exc_role.value.code == "not_allowed"

    with pytest.raises(ActionError) as exc_inspect:
        process_action(sess.id, parts["agent"].id, "rescue_inspect", {"command": "help"}, 2)
    assert exc_inspect.value.code == "not_allowed"

    # Hacker inspects help command & unlocks hint #1
    res_help = process_action(sess.id, parts["hacker"].id, "rescue_inspect", {"command": "help"}, 3)
    assert "commands" in res_help.feedback

    res_hint = process_action(sess.id, parts["hacker"].id, "rescue_hint", {}, 4)
    assert res_hint.feedback["level"] == 1
    assert res_hint.feedback["hints_left"] == 1  # Normal budget is 2 -> 1 left

    # Agent tries wrong submission -> incurs strike + diagnostic without crashing
    res_wrong = process_action(sess.id, parts["agent"].id, "rescue_submit", {"edges": []}, 5)
    assert res_wrong.feedback["correct"] is False
    sess.refresh_from_db()
    assert sess.world_state["strikes"] == 1

    # Solve all 5 mixed challenges cleanly via Agent
    seq = 10
    while True:
        sess.refresh_from_db()
        if sess.status == GameSession.Status.WON:
            break
        rescue_state = sess.world_state["puzzles"]["rescue"]
        idx = rescue_state["current_index"]
        ch = rescue_state["secrets"]["challenges"][idx]
        payload = _build_valid_payload_for_challenge(ch)
        process_action(sess.id, parts["agent"].id, "rescue_connect", payload, seq)
        seq += 1
        process_action(sess.id, parts["agent"].id, "rescue_submit", payload, seq)
        seq += 1

    sess.refresh_from_db()
    assert sess.status == GameSession.Status.WON
    assert sess.world_state["progress"] == {"solved": 5, "required": 5}

    # Verify deterministic replay & hash chain integrity
    events = list(sess.events.order_by("seq"))
    report = verify_replay(sess, events, sess.initial_state)
    assert report.chain == "verified"
    assert report.replay == "verified"
    assert report.final_state == "match"
    assert report.problems == []

    # Check play view renders cleanly for agent & end screen
    play_resp = clients["agent"].get(f"/play/{sess.room_code}/")
    assert play_resp.status_code == 200
    assert b"rescue.css" in play_resp.content


@pytest.mark.django_db
def test_system_rescue_4p_support_and_mission_http_create() -> None:
    host = Client()
    host.get("/")
    mission_resp = host.get("/mission/")
    assert mission_resp.status_code == 200
    assert b"mission-rescue-panel" in mission_resp.content
    assert b"mission-topic-panel" not in mission_resp.content
    assert b"ATLAS EXPEDITION" not in mission_resp.content

    resp = host.post(
        "/room/create/",
        data={
            "nickname": "Commander",
            "mode": "4P",
            "difficulty": "hard",
            "mission_type": "system_rescue",
            "mission_subject": "python",
            "mission_rounds": "7",
        },
    )
    assert resp.status_code == 302
    code = resp["Location"].strip("/").split("/")[-1]
    sess = GameSession.objects.get(room_code=code)
    assert sess.mission_type == GameSession.MissionType.SYSTEM_RESCUE
    assert sess.topic_id == "python"
    assert sess.quiz_rounds == 7

    sess, parts, _ = _setup_rescue_match(subject="python", rounds=3, mode="4P", difficulty="hard")
    # Hard timer = 12 minutes (720s)
    assert int((sess.expires_at - sess.started_at).total_seconds()) == 720
    coord_before = project(sess.world_state, role="coordinator")
    assert coord_before["puzzles"]["rescue"]["support_left"] == 1
    sup = process_action(
        sess.id, parts["coordinator"].id, "rescue_support", {"kind": "stabilize"}, 1
    )
    assert sup.feedback["bonus_s"] == 15
    assert sup.feedback["support_left"] == 0  # Hard gets 1 emergency support use
    sess.refresh_from_db()
    coord_after = project(sess.world_state, role="coordinator")
    assert coord_after["puzzles"]["rescue"]["support_left"] == 0
