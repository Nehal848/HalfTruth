"""Seed deterministic, reproducible HalfTruth room scenarios for agent/browser testing."""

from __future__ import annotations

import json
import os
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
os.environ.setdefault("SECRET_KEY", "scenario-seeder-local-dev-key-not-for-prod")

import django  # noqa: E402

django.setup()

from apps.game.bot import next_bot_actions  # noqa: E402
from apps.game.models import GameSession  # noqa: E402
from apps.game.pipeline import process_action  # noqa: E402
from apps.game.projector import project  # noqa: E402
from apps.game.rescue.validator import ChallengeValidator  # noqa: E402
from apps.lobby.services import (  # noqa: E402
    claim_role,
    create_room,
    join_room,
    set_ready,
    start_game,
)

SCENARIOS = (
    "lobby_full",
    "mid_game",
    "finished",
    "rescue_mid_game",
    "4p_lockout",
)


def _fill_room(mode: str, difficulty: str, mission: dict) -> tuple[GameSession, dict]:
    sess, p_hacker = create_room(
        f"scn-{mode}-h",
        "HostOps",
        mode=mode,
        difficulty=difficulty,
        mission=mission,
    )
    claim_role(sess, p_hacker, "hacker")
    set_ready(sess, p_hacker, True)
    parts = {"hacker": p_hacker}

    needed = ["analyst", "agent"] + (["coordinator"] if mode == "4P" else [])
    for role in needed:
        _, p = join_room(sess.room_code, f"scn-{mode}-{role}", f"Bot-{role.title()}")
        claim_role(sess, p, role)
        set_ready(sess, p, True)
        parts[role] = p
    return sess, parts


def create_scenario(name: str) -> dict[str, object]:
    """Create and return room URLs/details for a named scenario."""
    if name not in SCENARIOS:
        raise SystemExit(f"Unknown scenario '{name}'. Choose from: {', '.join(SCENARIOS)}")

    if name == "lobby_full":
        sess, _ = _fill_room("3P", "normal", {"type": "classic"})
        return {
            "scenario": name,
            "room_code": sess.room_code,
            "status": sess.status,
            "lobby_url": f"/room/{sess.room_code}/",
        }

    if name == "mid_game":
        sess, parts = _fill_room("3P", "normal", {"type": "classic"})
        sess = start_game(sess, "scn-3P-h")
        process_action(sess.id, parts["hacker"].id, "terminal_cmd", {"cmd": "diag"}, 1)
        sess.refresh_from_db()
        return {
            "scenario": name,
            "room_code": sess.room_code,
            "status": sess.status,
            "play_url": f"/play/{sess.room_code}/",
            "judge_url": f"/spectate/{sess.room_code}/?token={sess.judge_token}",
        }

    if name == "finished":
        sess, parts = _fill_room("3P", "normal", {"type": "classic"})
        sess = start_game(sess, "scn-3P-h")
        seq = 1
        while sess.status == GameSession.Status.ACTIVE:
            projs = {r: project(sess.world_state, r) for r in ("hacker", "analyst", "agent")}
            for act in next_bot_actions(projs):
                process_action(sess.id, parts[act["role"]].id, act["action"], act["payload"], seq)
                seq += 1
            sess.refresh_from_db()
        return {
            "scenario": name,
            "room_code": sess.room_code,
            "status": sess.status,
            "replay_url": f"/replay/{sess.room_code}/",
        }

    if name == "rescue_mid_game":
        sess, parts = _fill_room(
            "3P", "normal", {"type": "system_rescue", "subject": "networking", "rounds": 3}
        )
        sess = start_game(sess, "scn-3P-h")
        first_ch = sess.world_state["puzzles"]["rescue"]["secrets"]["challenges"][0]
        rules = first_ch["validation_rules"]
        payload = {
            "edges": rules.get("expected_edges", []),
            "assignments": rules.get("expected_assignments", {}),
        }
        if not ChallengeValidator.validate_submission(first_ch, payload).correct:
            raise RuntimeError("Invalid scenario payload for rescue_mid_game.")
        process_action(sess.id, parts["agent"].id, "rescue_submit", payload, 1)
        sess.refresh_from_db()
        return {
            "scenario": name,
            "room_code": sess.room_code,
            "status": sess.status,
            "play_url": f"/play/{sess.room_code}/",
        }

    # 4p_lockout
    sess, parts = _fill_room("4P", "hard", {"type": "classic"})
    sess = start_game(sess, "scn-4P-h")
    ws = sess.world_state
    ws["environment"]["lockout_until_ms"] = int(
        (sess.started_at + timedelta(seconds=30)).timestamp() * 1000
    )
    sess.world_state = ws
    sess.save(update_fields=["world_state"])
    return {
        "scenario": name,
        "room_code": sess.room_code,
        "status": sess.status,
        "play_url": f"/play/{sess.room_code}/",
        "judge_url": f"/spectate/{sess.room_code}/?token={sess.judge_token}",
    }


if __name__ == "__main__":
    chosen = sys.argv[1] if len(sys.argv) > 1 else "mid_game"
    print(json.dumps(create_scenario(chosen), indent=2))
