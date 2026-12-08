"""Whitelist state projector for per-role views and judge inspection."""

import copy
from datetime import datetime
from typing import Any

from django.conf import settings
from django.utils import timezone

import apps.game.puzzles  # noqa: F401
from apps.game.environment import compute_environment
from apps.game.puzzles import registry


def compute_duration_ms(
    mode: str,
    difficulty: str,
    started_at: datetime | None = None,
    expires_at: datetime | None = None,
    *,
    extended_seconds: int = 0,
    strike_penalties_ms: int = 0,
    mission_type: str = "classic",
) -> int:
    """Return original configured duration in milliseconds (or derived if unextended)."""
    if started_at is not None and expires_at is not None:
        base = int((expires_at - started_at).total_seconds() * 1000)
        return max(0, base - extended_seconds * 1000 + strike_penalties_ms)
    if mission_type == "system_rescue":
        rescue_map = getattr(settings, "SYSTEM_RESCUE_DURATION_SECONDS", {})
        if difficulty in rescue_map:
            return int(rescue_map[difficulty]) * 1000
    if (
        mode in settings.GAME_DURATION_SECONDS
        and difficulty in settings.GAME_DURATION_SECONDS[mode]
    ):
        return int(settings.GAME_DURATION_SECONDS[mode][difficulty]) * 1000
    return 720000


def build_ops_manual(thresholds: dict[str, int]) -> dict[str, Any]:
    """Build the Analyst Operations Manual with exact thresholds and qualitative heat rules."""
    htc = int(thresholds["hacker_terminal_comms"])
    ov = int(thresholds["otp_vault"])
    arv = int(thresholds["auth_reveal_vault"])
    return {
        "thresholds": {
            "hacker_terminal_comms": htc,
            "otp_vault": ov,
            "auth_reveal_vault": arv,
        },
        "rules": [
            f"Hacker terminal commands (diag, scan) require Comms power >= {htc}%.",
            f"Agent Auth and OTP submission require Vault power >= {ov}%.",
            f"Coordinator Auth Code readout unlocks only while Vault power >= {arv}%.",
            "Shifting power toward Vault accelerates heat buildup; high Comms reduces buildup.",
            (
                "Vents cool the reactor while open; opening too many at once is blocked "
                "and each toggle triggers a cooldown."
            ),
            "Every accepted Hacker or Agent action adds an activity heat spike.",
            (
                "Reaching max heat triggers an Overheat: +1 strike, partial thermal reset, "
                "and a temporary lockout on Hacker and Agent actions."
            ),
            (
                "Dead-Man Override is single-use below the thermal safety cap to add "
                "emergency time at the cost of a heat spike."
            ),
        ],
    }


def project(
    state: dict[str, Any],
    role: str,
    *,
    version: int | None = None,
    status: str | None = None,
    duration_ms: int | None = None,
    started_at: datetime | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return a strict whitelist projection of `state` for `role`."""
    meta = state.get("meta", {})
    mode = meta.get("mode", "3P")
    difficulty = meta.get("difficulty", "normal")
    mission_type = str(meta.get("mission_type") or state.get("mission", {}).get("type", "classic"))
    resolved_duration_ms = (
        compute_duration_ms(mode, difficulty, mission_type=mission_type)
        if duration_ms is None
        else duration_ms
    )
    revealed_hacker = copy.deepcopy(state.get("revealed", {}).get("hacker", {}))

    puzzles_view: dict[str, Any] = {}
    for key, pstate in state.get("puzzles", {}).items():
        puzzle = registry.get(key)
        if puzzle is None:
            continue
        pview = puzzle.project(pstate, role)
        if role == "hacker":
            if key == "wires" and revealed_hacker.get("serial"):
                pview["serial"] = pstate["hidden"]["hacker"]["serial"]
            elif key == "otp" and revealed_hacker.get("feed"):
                pview["header"] = pstate["hidden"]["hacker"]["header"]
                pview["feed"] = pstate["hidden"]["hacker"]["feed"]
        puzzles_view[key] = pview

    private: dict[str, Any] = {}
    if role == "hacker":
        private["revealed"] = revealed_hacker
        if revealed_hacker.get("serial") and "wires" in state.get("puzzles", {}):
            private["serial"] = state["puzzles"]["wires"]["hidden"]["hacker"]["serial"]
        if revealed_hacker.get("feed") and "otp" in state.get("puzzles", {}):
            private["header"] = state["puzzles"]["otp"]["hidden"]["hacker"]["header"]
            private["feed"] = state["puzzles"]["otp"]["hidden"]["hacker"]["feed"]
    elif role == "analyst":
        if "wires" in state.get("puzzles", {}):
            private["rulebook"] = list(state["puzzles"]["wires"]["hidden"]["analyst"]["rulebook"])
        if "otp" in state.get("puzzles", {}):
            private["header_table"] = copy.deepcopy(
                state["puzzles"]["otp"]["hidden"]["analyst"]["header_table"]
            )
            private["led_table"] = copy.deepcopy(
                state["puzzles"]["otp"]["hidden"]["analyst"]["led_table"]
            )
    elif role == "agent":
        if "wires" in state.get("puzzles", {}):
            private["wires"] = copy.deepcopy(state["puzzles"]["wires"]["hidden"]["agent"]["wires"])
        if "otp" in state.get("puzzles", {}):
            otp_pstate = state["puzzles"]["otp"]
            private["led"] = otp_pstate["hidden"]["agent"]["led"]
            private["otp_length"] = otp_pstate["public"]["otp_length"]
            private["otp_attempts"] = otp_pstate["attempts"]
            if "auth" in otp_pstate:
                private["auth_status"] = otp_pstate["auth"]["status"]
    elif role == "coordinator":
        if mode != "4P" or "environment" not in state:
            private["comms_status"] = "standby"
            private["vault_status"] = "standby"

    # Include any custom/test-only registered puzzle projections in private
    for key, pview in puzzles_view.items():
        if key not in ("wires", "otp"):
            private[key] = copy.deepcopy(pview)

    projected: dict[str, Any] = {
        "version": state.get("version", 0) if version is None else version,
        "status": state.get("status", "ACTIVE") if status is None else status,
        "mode": mode,
        "difficulty": difficulty,
        "role": role,
        "timing": {"duration_ms": resolved_duration_ms},
        "strikes": state["strikes"],
        "max_strikes": state["max_strikes"],
        "progress": copy.deepcopy(state["progress"]),
        "puzzles": puzzles_view,
        "private": private,
        "revealed": revealed_hacker if role == "hacker" else {},
    }
    if "theme_pack" in state:
        projected["theme_pack"] = copy.deepcopy(state["theme_pack"])
    if "skin" in state:
        projected["skin"] = copy.deepcopy(state["skin"])
    if "sequence" in state:
        seq = state["sequence"]
        idx = int(seq.get("index", 0))
        sched = seq.get("schedule", [])
        projected["sequence"] = {
            "schedule": list(sched),
            "index": idx,
            "active_item": sched[idx] if 0 <= idx < len(sched) else None,
            "items": dict(seq.get("items", {})),
            "round_expires_at_ms": seq.get("round_expires_at_ms"),
        }
    if "education_meta" in state:
        projected["education_meta"] = copy.deepcopy(state["education_meta"])
    if "rescue_meta" in state:
        projected["rescue_meta"] = copy.deepcopy(state["rescue_meta"])
    if "mission" in state:
        projected["mission"] = copy.deepcopy(state["mission"])

    env_now = timezone.now() if (started_at is not None and now is None) else now
    if "environment" in state and mode == "4P":
        full_env = compute_environment(
            state,
            started_at,
            env_now,
            include_secret_fields=True,
        )
        thresholds = full_env.get("thresholds", {})
        power = full_env["power"]
        lockout_until_ms = full_env.get("lockout_until_ms")
        server_t = int(full_env["server_t"])
        locked = lockout_until_ms is not None and server_t < int(lockout_until_ms)

        if role == "coordinator":
            projected["environment"] = compute_environment(state, started_at, env_now)
        elif role == "hacker":
            req_comms = int(thresholds.get("hacker_terminal_comms", 0))
            projected["systems"] = {
                "comms_online": int(power["comms"]) >= req_comms,
                "locked": locked,
                "lockout_until_ms": lockout_until_ms,
            }
        elif role == "agent":
            req_vault = int(thresholds.get("otp_vault", 0))
            auth_ok = state.get("puzzles", {}).get("otp", {}).get("auth", {}).get("status") == "ok"
            projected["systems"] = {
                "vault_online": int(power["vault"]) >= req_vault,
                "auth_ok": auth_ok,
                "locked": locked,
                "lockout_until_ms": lockout_until_ms,
            }
        elif role == "analyst":
            projected["systems"] = {
                "locked": locked,
                "lockout_until_ms": lockout_until_ms,
            }
            if thresholds:
                projected["ops_manual"] = build_ops_manual(thresholds)
    else:
        # 3P preserves Phase 5 optional test evaluator hook; returns {} when none registered
        env_data = compute_environment(state, started_at, env_now)
        if env_data:
            projected["environment"] = env_data

    return projected


def project_judge(
    state: dict[str, Any],
    *,
    version: int = 0,
    status: str = "ACTIVE",
    duration_ms: int | None = None,
    started_at: datetime | None = None,
    now: datetime | None = None,
    events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return full raw state including secrets and recent events for the judge view."""
    meta = state.get("meta", {})
    mode = meta.get("mode", "3P")
    difficulty = meta.get("difficulty", "normal")
    mission_type = str(meta.get("mission_type") or state.get("mission", {}).get("type", "classic"))
    resolved_duration_ms = (
        compute_duration_ms(mode, difficulty, mission_type=mission_type)
        if duration_ms is None
        else duration_ms
    )
    out: dict[str, Any] = {
        "version": version,
        "status": status,
        "timing": {"duration_ms": resolved_duration_ms},
        "state": copy.deepcopy(state),
        "events": list(events or []),
    }
    env_now = timezone.now() if (started_at is not None and now is None) else now
    env_data = compute_environment(
        state,
        started_at,
        env_now,
        include_secret_fields="environment" in state,
    )
    if env_data:
        out["environment"] = env_data
    return out


def collect_secret_values(state: dict[str, Any]) -> dict[str, list[str]]:
    """Collect sensitive values per owner/category for automated no-leak assertions."""
    secrets_map: dict[str, list[str]] = {
        "solution": [],
        "hacker": [],
        "analyst": [],
        "agent": [],
    }
    puzzles = state.get("puzzles", {})

    if "wires" in puzzles:
        wires_p = puzzles["wires"]
        secrets_map["solution"].append(str(wires_p["secrets"]["solution"]))
        secrets_map["hacker"].append(wires_p["hidden"]["hacker"]["serial"])
        secrets_map["analyst"].extend(wires_p["hidden"]["analyst"]["rulebook"])

    if "otp" in puzzles:
        otp_p = puzzles["otp"]
        secrets_map["solution"].append(str(otp_p["secrets"]["answer"]))
        secrets_map["hacker"].extend(
            [
                otp_p["hidden"]["hacker"]["feed"],
                otp_p["secrets"]["cipher"],
            ]
        )
        secrets_map["hacker_header"] = [otp_p["hidden"]["hacker"]["header"]]

    secrets_block = state.get("secrets", {})
    auth_code = secrets_block.get("auth_code")
    if auth_code:
        secrets_map["coordinator"] = [str(auth_code)]

    thresholds = secrets_block.get("env_thresholds", {})
    if thresholds:
        secrets_map["analyst_thresholds"] = [
            str(thresholds["hacker_terminal_comms"]),
            str(thresholds["otp_vault"]),
            str(thresholds["auth_reveal_vault"]),
        ]

    env = state.get("environment")
    if env:
        heat_val = env.get("heat", {}).get("value")
        secrets_map["coordinator_env"] = [
            str(env["power"]["comms"]),
            str(env["power"]["vault"]),
            str(heat_val),
        ]

    return secrets_map
