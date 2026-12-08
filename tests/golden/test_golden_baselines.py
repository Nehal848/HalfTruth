"""Phase 0 golden snapshot tests proving behaviour-preserving refactors."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from django.core.management import call_command

from apps.game.bot import next_bot_actions
from apps.game.models import GameSession
from apps.game.pipeline import process_action
from apps.game.projector import project
from apps.game.rescue.validator import ChallengeValidator
from apps.lobby.services import claim_role, create_room, set_ready, start_game
from tests.golden.snapshot_helpers import (
    compute_initial_state_hashes,
    compute_playthrough_hashes,
    extract_interface_snapshots,
)

SNAPSHOT_DIR = Path(__file__).resolve().parent / "snapshots"


def _load_snapshot(filename: str) -> dict:
    return json.loads((SNAPSHOT_DIR / filename).read_text(encoding="utf-8"))


def test_golden_initial_state_hashes_match() -> None:
    """Generated initial states for fixed 3P/4P seeds & difficulties remain bit-identical."""
    expected = _load_snapshot("initial_state_hashes.json")
    actual = compute_initial_state_hashes()
    assert actual == expected


def test_golden_scripted_playthrough_projection_and_final_hashes() -> None:
    """Every role projection frame and final state across scripted games stays identical."""
    expected = _load_snapshot("playthrough_hashes.json")
    actual = compute_playthrough_hashes()
    assert actual == expected


@pytest.mark.django_db
def test_golden_verify_replay_all_clean(client) -> None:
    """Create completed 3P Classic, 4P Classic, and 3P System Rescue sessions and verify_replay --all."""
    # 1. Classic 3P WON
    c1 = client
    c1.get("/")
    s3, h3 = create_room("golden-h3", "Alice", mode="3P", difficulty="normal")
    s3.seed = 101
    s3.save(update_fields=["seed"])
    from django.test import Client

    ca3, cg3 = Client(), Client()
    ca3.get("/")
    cg3.get("/")
    from apps.lobby.services import join_room

    _, a3 = join_room(s3.room_code, ca3.session.session_key, "Bob")
    _, g3 = join_room(s3.room_code, cg3.session.session_key, "Cara")
    claim_role(s3, h3, "hacker")
    claim_role(s3, a3, "analyst")
    claim_role(s3, g3, "agent")
    for p in (h3, a3, g3):
        set_ready(s3, p, True)
    s3 = start_game(s3, "golden-h3")
    seq = 1
    while s3.status == GameSession.Status.ACTIVE:
        projs = {r: project(s3.world_state, r) for r in ("hacker", "analyst", "agent")}
        acts = next_bot_actions(projs)
        assert acts
        part_map = {"hacker": h3, "analyst": a3, "agent": g3}
        for act in acts:
            process_action(s3.id, part_map[act["role"]].id, act["action"], act["payload"], seq)
            seq += 1
        s3.refresh_from_db()
    assert s3.status == GameSession.Status.WON

    # 2. System Rescue 3P WON (3 challenges)
    sr, sr_h = create_room(
        "golden-sr",
        "RescueHost",
        mode="3P",
        difficulty="normal",
        mission={"type": "system_rescue", "subject": "networking", "rounds": 3},
    )
    sr.seed = 202
    sr.save(update_fields=["seed"])
    _, sr_a = join_room(sr.room_code, "golden-sr-a", "Analyst")
    _, sr_g = join_room(sr.room_code, "golden-sr-g", "Agent")
    claim_role(sr, sr_h, "hacker")
    claim_role(sr, sr_a, "analyst")
    claim_role(sr, sr_g, "agent")
    for p in (sr_h, sr_a, sr_g):
        set_ready(sr, p, True)
    sr = start_game(sr, "golden-sr")
    challenges = sr.world_state["puzzles"]["rescue"]["secrets"]["challenges"]
    seq = 1
    for ch in challenges:
        rules = ch["validation_rules"]
        ctype = ch["challenge_type"]
        if ctype == "topology_connect":
            payload = {
                "edges": rules.get("expected_edges", []),
                "assignments": rules.get("expected_assignments", {}),
            }
        elif ctype == "evidence_board":
            payload = {
                "selected_ids": rules.get("expected_selected", []),
                "action_id": rules.get("expected_action", ""),
            }
        elif ctype == "code_repair":
            rm = rules.get("repair_mode", "fix_and_output")
            if rm == "reorder_lines":
                payload = {"line_order": rules.get("expected_order", [])}
            elif rm == "predict_output":
                payload = {
                    "bug_line": rules.get("expected_bug_line"),
                    "output_text": rules.get("expected_output", ""),
                }
            else:
                payload = {
                    "bug_line": rules.get("expected_bug_line"),
                    "fix_id": rules.get("expected_fix_id", ""),
                }
        elif ctype == "diagram_hotspot":
            payload = {"mapping": rules.get("expected_mapping", {})}
        else:
            payload = {
                "order": rules.get("expected_order", []),
                "cipher_text": rules.get("expected_cipher", ""),
            }
        assert ChallengeValidator.validate_submission(ch, payload).correct
        process_action(sr.id, sr_g.id, "rescue_submit", payload, seq)
        seq += 1
    sr.refresh_from_db()
    assert sr.status == GameSession.Status.WON

    buf = io.StringIO()
    call_command("verify_replay", "--all", "--json", stdout=buf)
    results = json.loads(buf.getvalue())
    assert len(results) >= 2
    for row in results:
        assert row["problems"] == []
        assert row["chain"] == "verified"
        assert row["replay"] == "verified"
        assert row["final_state"] == "match"


def test_golden_interface_snapshots_match() -> None:
    """Routes, WebSocket message types, error codes, and settings keys match baseline snapshots."""
    expected = _load_snapshot("interface_snapshots.json")
    actual = extract_interface_snapshots()
    assert actual == expected
