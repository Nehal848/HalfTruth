"""Broadcast layer separating player role groups and the read-only judge group."""

import logging
import time
from datetime import datetime
from typing import Any

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

from apps.core.prom_metrics import record_broadcast_metric
from apps.game import projector
from apps.game.environment import compute_environment
from apps.game.events import serialize_judge_event
from apps.game.metrics import record_latency
from apps.game.models import GameEventLog, GameSession
from apps.game.presence import build_players_presence
from apps.game.puzzles.wires import SERIAL_PROPERTIES, WIRE_FACTS, resolve_target

logger = logging.getLogger("apps.game.broadcast")


def _safe_group_send(channel_layer: Any, group: str, message: dict[str, Any]) -> bool:
    """Send to a Channels group without crashing post-commit hooks when Redis is unreachable."""
    try:
        async_to_sync(channel_layer.group_send)(group, message)
        return True
    except Exception as exc:
        logger.warning(
            "broadcast_group_send_failed group=%s type=%s error=%s",
            group,
            message.get("type"),
            exc,
        )
        return False


def game_group_name(session_id: Any) -> str:
    return f"game_{session_id}"


def role_group_name(session_id: Any, role: str) -> str:
    return f"game_{session_id}_{role}"


def judge_group_name(session_id: Any) -> str:
    return f"game_{session_id}_judge"


def roles_for_mode(mode: str) -> tuple[str, ...]:
    if mode == GameSession.Mode.FOUR_PLAYER:
        return ("hacker", "analyst", "agent", "coordinator")
    return ("hacker", "analyst", "agent")


def build_answer_key(
    state: dict[str, Any],
    *,
    started_at: datetime | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Derive a display-friendly answer key purely from world_state (judge-only)."""
    puzzles = state.get("puzzles", {})
    key_summary: dict[str, Any] = {
        "strikes_allowed": state.get("max_strikes", 3),
        "strikes_used": state.get("strikes", 0),
    }

    if "wires" in puzzles:
        wires_p = puzzles["wires"]
        solution_id = wires_p["secrets"]["solution"]
        wires_list = wires_p["hidden"]["agent"]["wires"]
        serial = wires_p["hidden"]["hacker"]["serial"]
        rules_list = wires_p["secrets"]["rules"]
        rulebook_lines = wires_p["hidden"]["analyst"]["rulebook"]
        target_wire = next((w for w in wires_list if w["id"] == solution_id), None)

        fired_idx = len(rules_list)
        fired_text = rulebook_lines[-1] if rulebook_lines else ""
        fired_target = rules_list[-1]["then"] if rules_list else ""
        for idx, rule in enumerate(rules_list):
            cond = rule.get("if", {})
            serial_key = cond.get("serial")
            wire_key = cond.get("wire")
            if serial_key is not None and not SERIAL_PROPERTIES[serial_key][0](serial):
                continue
            if wire_key is not None and not WIRE_FACTS[wire_key][0](wires_list):
                continue
            if resolve_target(wires_list, rule["then"]) is not None:
                fired_idx = idx + 1
                fired_text = rulebook_lines[idx] if idx < len(rulebook_lines) else ""
                fired_target = rule["then"]
                break

        key_summary["wires"] = {
            "status": wires_p.get("status", "pending"),
            "solution_id": solution_id,
            "wire": target_wire,
            "serial": serial,
            "fired_rule_index": fired_idx,
            "fired_rule_text": fired_text,
            "fired_target": fired_target,
        }

    if "otp" in puzzles:
        otp_p = puzzles["otp"]
        header = otp_p["hidden"]["hacker"]["header"]
        led = otp_p["hidden"]["agent"]["led"]
        shift_pattern = otp_p["hidden"]["analyst"]["header_table"].get(header, {})
        led_modifier = otp_p["hidden"]["analyst"]["led_table"].get(led, "")
        key_summary["otp"] = {
            "status": otp_p.get("status", "pending"),
            "answer": otp_p["secrets"]["answer"],
            "cipher": otp_p["secrets"]["cipher"],
            "header": header,
            "shift_pattern": shift_pattern,
            "led": led,
            "led_modifier": led_modifier,
        }

    if "environment" in state or state.get("meta", {}).get("mode") == "4P":
        secrets_block = state.get("secrets", {})
        thresholds = secrets_block.get("env_thresholds", {})
        auth_code = secrets_block.get("auth_code")
        auth_status = puzzles.get("otp", {}).get("auth", {}).get("status", "pending")
        arv = int(thresholds.get("auth_reveal_vault", 75))
        htc = int(thresholds.get("hacker_terminal_comms", 50))
        ov = int(thresholds.get("otp_vault", 50))
        key_summary["coordinator"] = {
            "thresholds": dict(thresholds),
            "auth_code": auth_code,
            "auth_status": auth_status,
            "power_plan": [
                (
                    f"1. Shift Comms {100 - arv}% / Vault {arv}% "
                    f"so Coordinator reveals Auth {auth_code}"
                ),
                (
                    f"2. Shift Comms {htc}% / Vault {100 - htc}% "
                    f"(>= {htc}% Comms for diag/scan, >= {ov}% Vault for Auth & OTP)"
                ),
            ],
            "live": compute_environment(
                state,
                started_at=started_at,
                now=now,
                include_secret_fields=True,
            ),
        }

    return key_summary


def build_judge_payload(
    session: GameSession,
    *,
    now: datetime | None = None,
    precomputed_views: dict[str, dict[str, Any]] | None = None,
    precomputed_players: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build per-role views, full state, answer_key, players, and timing for judges."""
    current = timezone.now() if now is None else now
    duration_ms = projector.compute_duration_ms(
        session.mode,
        session.difficulty,
        session.started_at,
        session.expires_at,
    )
    views = (
        precomputed_views
        if precomputed_views is not None
        else {
            role: projector.project(
                session.world_state,
                role,
                version=session.version,
                status=session.status,
                duration_ms=duration_ms,
                started_at=session.started_at,
                now=current,
            )
            for role in roles_for_mode(session.mode)
        }
    )
    full = projector.project_judge(
        session.world_state,
        version=session.version,
        status=session.status,
        duration_ms=duration_ms,
        started_at=session.started_at,
        now=current,
    )
    answer_key = build_answer_key(session.world_state, started_at=session.started_at, now=current)
    players = (
        precomputed_players
        if precomputed_players is not None
        else build_players_presence(session, now=current)
    )

    return {
        "version": session.version,
        "session": {
            "room_code": session.room_code,
            "mode": session.mode,
            "difficulty": session.difficulty,
            "status": session.status,
        },
        "views": views,
        "full": full,
        "answer_key": answer_key,
        "players": players,
        "timing": {"duration_ms": duration_ms},
    }


def build_ai_comms(session: GameSession) -> dict[str, Any] | None:
    """Return AI teammate relay hints only when bot participants exist in the room."""
    bot_roles = set(
        session.participants.filter(session_key__startswith="bot:").values_list("role", flat=True)
    )
    if not bot_roles:
        return None

    state = session.world_state or {}
    puzzles = state.get("puzzles", {})
    answer_key = build_answer_key(state, started_at=session.started_at)
    comms: dict[str, Any] = {"bot_roles": sorted(r for r in bot_roles if r)}

    quiz = puzzles.get("quiz")
    if isinstance(quiz, dict):
        questions = quiz.get("secrets", {}).get("questions", [])
        idx = int(quiz.get("current_round", 0))
        comms["quiz_solved"] = quiz.get("status") == "solved"
        if 0 <= idx < len(questions):
            q_obj = questions[idx]
            comms["round"] = idx + 1
            comms["rounds"] = len(questions)
            if "analyst" in bot_roles:
                comms["analyst_question"] = q_obj.get("q", "")
            if "hacker" in bot_roles:
                comms["hacker_clue"] = q_obj.get("c", "")

    wires_key = answer_key.get("wires")
    if isinstance(wires_key, dict) and wires_key.get("status") != "solved":
        if "hacker" in bot_roles or "analyst" in bot_roles:
            wire = wires_key.get("wire") or {}
            color = str(wire.get("color", "")).upper()
            pattern = str(wire.get("pattern", ""))
            pos = wire.get("id", "")
            comms["wire_hint"] = f"Serial {wires_key.get('serial', '')} -> Cut Wire #{pos} ({color} {pattern})".strip()

    otp_key = answer_key.get("otp")
    if isinstance(otp_key, dict) and otp_key.get("status") != "solved":
        if "hacker" in bot_roles or "analyst" in bot_roles:
            comms["otp_hint"] = (
                f"Header {otp_key.get('header', '')} + LED {otp_key.get('led', '')} "
                f"-> Enter {otp_key.get('answer', '')}"
            )

    coord_key = answer_key.get("coordinator")
    if isinstance(coord_key, dict) and "coordinator" in bot_roles:
        comms["coord_auth_code"] = coord_key.get("auth_code")

    return comms


def broadcast_state(
    session: GameSession,
    *,
    server_now: datetime | None = None,
    team_event: dict[str, Any] | None = None,
    team_events: list[dict[str, Any]] | None = None,
    judge_events: list[GameEventLog] | None = None,
    rem_ms: int | None = None,
    end_result: str | None = None,
    end_reason: str | None = None,
) -> None:
    """Broadcast player projections first, then judge state/events, clock, and end."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return

    t0 = time.perf_counter()
    current = timezone.now() if server_now is None else server_now
    duration_ms = projector.compute_duration_ms(
        session.mode,
        session.difficulty,
        session.started_at,
        session.expires_at,
    )

    ai_comms = build_ai_comms(session)

    # 1. Player role groups first so spectator load never delays player frames
    role_views: dict[str, dict[str, Any]] = {}
    for role in roles_for_mode(session.mode):
        projected = projector.project(
            session.world_state,
            role,
            version=session.version,
            status=session.status,
            duration_ms=duration_ms,
            started_at=session.started_at,
            now=current,
        )
        role_views[role] = projected
        msg_payload: dict[str, Any] = {
            "type": "game.state",
            "version": session.version,
            "state": projected,
        }
        if ai_comms is not None:
            msg_payload["ai_comms"] = ai_comms
        _safe_group_send(
            channel_layer,
            role_group_name(session.id, role),
            msg_payload,
        )

    all_team_events: list[dict[str, Any]] = list(team_events or [])
    if team_event is not None:
        all_team_events.append(team_event)

    for ev_msg in all_team_events:
        _safe_group_send(
            channel_layer,
            game_group_name(session.id),
            {
                "type": "game.event",
                "event": ev_msg,
            },
        )

    if rem_ms is not None:
        clock_msg = {
            "type": "game.clock",
            "remaining_ms": rem_ms,
            "server_t": int(current.timestamp() * 1000),
        }
        _safe_group_send(channel_layer, game_group_name(session.id), clock_msg)
        _safe_group_send(channel_layer, judge_group_name(session.id), clock_msg)

    # 2. Judge group (single fan-out per message type)
    judge_payload = build_judge_payload(
        session,
        now=current,
        precomputed_views=role_views,
        precomputed_players=[],
    )
    _safe_group_send(
        channel_layer,
        judge_group_name(session.id),
        {
            "type": "judge.state",
            "version": session.version,
            "views": judge_payload["views"],
            "full": judge_payload["full"],
            "answer_key": judge_payload["answer_key"],
            "status": session.status,
        },
    )

    if judge_events:
        for ev in judge_events:
            _safe_group_send(
                channel_layer,
                judge_group_name(session.id),
                {
                    "type": "judge.event",
                    "event": serialize_judge_event(ev, session.started_at),
                },
            )

    if end_result is not None and end_reason is not None:
        summary = {
            "strikes": session.world_state.get("strikes", 0),
            "progress": session.world_state.get("progress", {}),
            "reason": end_reason,
        }
        player_end = {
            "type": "game.end",
            "result": end_result,
            "reason": end_reason,
            "summary": summary,
        }
        judge_end = {
            "type": "game.end",
            "result": end_result,
            "reason": end_reason,
            "version": session.version,
            "summary": summary,
        }
        _safe_group_send(channel_layer, game_group_name(session.id), player_end)
        _safe_group_send(channel_layer, judge_group_name(session.id), judge_end)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    record_latency(session.id, "broadcast_ms", elapsed_ms)
    record_broadcast_metric(session.mode, elapsed_ms / 1000.0)


def broadcast_presence(session: GameSession, *, now: datetime | None = None) -> None:
    """Broadcast updated player presence to both players and judges."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    players = build_players_presence(session, now=now)
    _safe_group_send(
        channel_layer,
        game_group_name(session.id),
        {"type": "game.presence", "players": players},
    )
    _safe_group_send(
        channel_layer,
        judge_group_name(session.id),
        {"type": "presence.update", "players": players},
    )


def broadcast_judge_revoke(session: GameSession) -> None:
    """Instruct all connected judge sockets for `session` to revoke and close 4410."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return
    _safe_group_send(
        channel_layer,
        judge_group_name(session.id),
        {"type": "judge.revoke"},
    )
