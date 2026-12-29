"""Pure deterministic replay and integrity-verification engine.

Contract: zero DB queries, zero Channels calls, zero wall-clock reads, zero randomness.
"""

import copy
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings

from apps.game import environment, projector, rules
from apps.game.broadcast import roles_for_mode
from apps.game.canonical import canonical_json, sha256_hex
from apps.game.events import derive_event_tag
from apps.game.generator import generate_state
from apps.game.puzzles.base import ActionContext, RuleError
from apps.replay.classify import (
    CLASS_DERIVED,
    CLASS_INPUT,
    CLASS_RECORDED,
    canonical_action_name,
    classify_event,
    event_summary,
)

GENESIS_HASH = "0" * 64
CHECKPOINT_INTERVAL = 25


@dataclass
class ReplayProblem:
    """Typed finding recorded during hash-chain or deterministic state replay."""

    code: str
    message: str
    seq: int | None = None
    at_ms: int | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "seq": self.seq,
            "at_ms": self.at_ms,
            "details": dict(self.details),
        }


@dataclass
class _NormalizedEvent:
    seq: int
    role: str
    action_type: str
    payload: dict[str, Any]
    result: dict[str, Any]
    raw_at_ms: int | None
    eff_at_ms: int
    prev_hash: str
    hash: str
    event_class: str


@dataclass
class ReplayResult:
    """Output of a pure `replay()` fold."""

    frames: list[dict[str, Any]]
    final_state: dict[str, Any]
    deadline_segments: list[dict[str, int]]
    problems: list[ReplayProblem]
    derived_events: list[dict[str, Any]]
    status: str | None = None
    reason: str | None = None
    base_ms: int = 0
    _checkpoints: dict[int, dict[str, Any]] = field(default_factory=dict, repr=False)
    _replay_steps: list[dict[str, Any]] = field(default_factory=list, repr=False)


@dataclass
class VerificationReport:
    """Four-part verification outcome for a replayed session or offline export."""

    chain: str
    replay: str
    final_state: str
    regeneration: str
    problems: list[dict[str, Any]]
    events: int
    head_hash: str

    @property
    def is_clean(self) -> bool:
        return (
            self.chain == "verified" and self.replay == "verified" and self.final_state == "match"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "chain": self.chain,
            "replay": self.replay,
            "final_state": self.final_state,
            "regeneration": self.regeneration,
            "problems": list(self.problems),
            "events": self.events,
            "head_hash": self.head_hash,
        }


def strip_per_request_fields(view: dict[str, Any]) -> dict[str, Any]:
    """Strip ephemeral per-request fields (`version`, `timing`, `server_t`) for equality checks."""
    out = copy.deepcopy(view)
    out.pop("version", None)
    out.pop("timing", None)
    env = out.get("environment")
    if isinstance(env, dict):
        env.pop("server_t", None)
    return out


def expand_frame_views(
    frames: list[dict[str, Any]],
    roles: tuple[str, ...],
) -> list[dict[str, dict[str, Any]]]:
    """Reconstruct full per-role views for every frame from delta-encoded `frames`."""
    current: dict[str, dict[str, Any]] = {}
    expanded: list[dict[str, dict[str, Any]]] = []
    for frame in frames:
        delta_views = frame.get("views", {})
        for role in roles:
            if role in delta_views:
                current[role] = copy.deepcopy(delta_views[role])
        expanded.append({r: copy.deepcopy(current[r]) for r in roles if r in current})
    return expanded


def _get_attr_or_key(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _extract_meta(session_meta: Any, initial_state: dict[str, Any] | None) -> dict[str, Any]:
    state_meta = (initial_state or {}).get("meta", {})
    mode = _get_attr_or_key(session_meta, "mode") or state_meta.get("mode", "3P")
    difficulty = _get_attr_or_key(session_meta, "difficulty") or state_meta.get(
        "difficulty", "normal"
    )
    seed = _get_attr_or_key(session_meta, "seed", state_meta.get("final_seed"))
    final_seed = state_meta.get("final_seed", seed)
    status = _get_attr_or_key(session_meta, "status")
    engine_version = str(_get_attr_or_key(session_meta, "engine_version", "1") or "1")
    world_state = _get_attr_or_key(session_meta, "world_state", None)
    room_code = _get_attr_or_key(session_meta, "room_code", "")
    return {
        "room_code": room_code,
        "mode": mode,
        "difficulty": difficulty,
        "seed": seed,
        "final_seed": final_seed,
        "status": status,
        "engine_version": engine_version,
        "world_state": world_state,
    }


def _normalize_events(events: list[Any], base_ms: int) -> list[_NormalizedEvent]:
    temp: list[dict[str, Any]] = []
    for ev in events:
        raw_seq = int(_get_attr_or_key(ev, "seq", 0))
        role = str(_get_attr_or_key(ev, "role", "") or "")
        action_type = str(_get_attr_or_key(ev, "action_type", ""))
        payload = copy.deepcopy(_get_attr_or_key(ev, "payload", {}) or {})
        result = copy.deepcopy(_get_attr_or_key(ev, "result", {}) or {})
        raw_at_ms = _get_attr_or_key(ev, "at_ms", None)
        if raw_at_ms is not None:
            raw_at_ms = int(raw_at_ms)
        prev_hash = str(_get_attr_or_key(ev, "prev_hash", "") or "")
        row_hash = str(_get_attr_or_key(ev, "hash", "") or "")
        temp.append(
            {
                "seq": raw_seq,
                "role": role,
                "action_type": action_type,
                "payload": payload,
                "result": result,
                "raw_at_ms": raw_at_ms,
                "prev_hash": prev_hash,
                "hash": row_hash,
                "event_class": classify_event(action_type),
            }
        )

    temp.sort(key=lambda e: e["seq"])
    prev_known = 0
    normalized: list[_NormalizedEvent] = []
    for item in temp:
        raw_at = item["raw_at_ms"]
        if raw_at is not None:
            eff = raw_at
            prev_known = eff
        else:
            payload_at = item["payload"].get("at_ms")
            if isinstance(payload_at, int) and not isinstance(payload_at, bool):
                eff = max(0, payload_at - base_ms) if payload_at >= 10**11 else payload_at
                prev_known = eff
            else:
                eff = prev_known
        normalized.append(
            _NormalizedEvent(
                seq=item["seq"],
                role=item["role"],
                action_type=item["action_type"],
                payload=item["payload"],
                result=item["result"],
                raw_at_ms=raw_at,
                eff_at_ms=eff,
                prev_hash=item["prev_hash"],
                hash=item["hash"],
                event_class=item["event_class"],
            )
        )
    return normalized


def _project_all_views(
    state: dict[str, Any],
    roles: tuple[str, ...],
    *,
    status: str,
    base_ms: int,
    rel_at_ms: int,
) -> dict[str, dict[str, Any]]:
    started_dt = environment.ms_to_dt(base_ms) if base_ms > 0 else None
    now_dt = environment.ms_to_dt(base_ms + rel_at_ms) if base_ms > 0 else None
    out: dict[str, dict[str, Any]] = {}
    for role in roles:
        proj = projector.project(
            state,
            role,
            status=status,
            started_at=started_dt,
            now=now_dt,
        )
        out[role] = strip_per_request_fields(proj)
    return out


def _project_for_frame(
    state: dict[str, Any],
    roles: tuple[str, ...],
    prev_views: dict[str, dict[str, Any]],
    *,
    frame_index: int,
    status: str,
    base_ms: int,
    rel_at_ms: int,
) -> dict[str, dict[str, Any]]:
    full_views = _project_all_views(
        state,
        roles,
        status=status,
        base_ms=base_ms,
        rel_at_ms=rel_at_ms,
    )
    if frame_index == 0:
        for r, v in full_views.items():
            prev_views[r] = copy.deepcopy(v)
        return full_views

    delta: dict[str, dict[str, Any]] = {}
    for r, v in full_views.items():
        if r not in prev_views or canonical_json(v) != canonical_json(prev_views[r]):
            delta[r] = v
            prev_views[r] = copy.deepcopy(v)
    return delta


def replay(
    session_meta: Any,
    initial_state: dict[str, Any] | None,
    events: list[Any],
) -> ReplayResult:
    """Deterministically fold `events` from `initial_state`, returning frames and problems."""
    if not initial_state or not isinstance(initial_state, dict):
        return ReplayResult(
            frames=[],
            final_state={},
            deadline_segments=[],
            problems=[
                ReplayProblem(
                    code="missing_initial_state",
                    message="Session does not have a stored initial_state snapshot.",
                )
            ],
            derived_events=[],
        )

    meta = _extract_meta(session_meta, initial_state)
    mode = meta["mode"]
    difficulty = meta["difficulty"]
    roles = roles_for_mode(mode)
    base_ms = int(initial_state.get("environment", {}).get("heat", {}).get("at_ms", 0))

    seq_sorted = _normalize_events(events, base_ms)
    problems: list[ReplayProblem] = []

    # Detect non-decreasing timestamp tampering on input/recorded logs when ordered by seq
    prev_non_derived_at: int | None = None
    for ev in seq_sorted:
        if ev.event_class != CLASS_DERIVED and ev.raw_at_ms is not None:
            if prev_non_derived_at is not None and ev.raw_at_ms < prev_non_derived_at:
                problems.append(
                    ReplayProblem(
                        code="at_ms_out_of_order",
                        message=(
                            f"Event seq={ev.seq} ({ev.action_type}) has at_ms={ev.raw_at_ms} "
                            f"earlier than prior event ({prev_non_derived_at})."
                        ),
                        seq=ev.seq,
                        at_ms=ev.raw_at_ms,
                    )
                )
            prev_non_derived_at = ev.raw_at_ms

    ordered = sorted(seq_sorted, key=lambda e: (e.eff_at_ms, e.seq))

    start_ev = next((e for e in ordered if e.action_type == "game_started"), None)
    original_duration_ms = int(
        (start_ev.payload.get("duration_ms") if start_ev else None)
        or projector.compute_duration_ms(mode, difficulty)
    )
    expires_ms = int(
        (start_ev.payload.get("expires_ms") if start_ev else None) or original_duration_ms
    )
    deadline_segments: list[dict[str, int]] = [{"from_ms": 0, "to_ms": expires_ms}]

    state = copy.deepcopy(initial_state)
    frames: list[dict[str, Any]] = []
    checkpoints: dict[int, dict[str, Any]] = {}
    replay_steps: list[dict[str, Any]] = []
    prev_views: dict[str, dict[str, Any]] = {}

    generated_derived: list[dict[str, Any]] = []
    unlogged_snapshots: list[dict[str, Any]] = []
    logged_derived: list[_NormalizedEvent] = []

    pending_override_checks: list[dict[str, Any]] = []
    pending_strike_penalty_checks: list[dict[str, Any]] = []
    matched_override_seqs: set[int] = set()
    matched_strike_penalty_seqs: set[int] = set()

    max_ext_seconds = int(settings.GAME_MAX_TOTAL_EXTENSION_SECONDS)
    strike_penalty_seconds = int(getattr(settings, "STRIKE_TIME_PENALTY_SECONDS", 0))

    ended = False
    ended_result: str | None = None
    ended_reason: str | None = None
    last_rel_ms = 0

    def _collect_prepare(target_rel_ms: int, *, respect_outcome: bool = True) -> None:
        nonlocal state
        if (
            (respect_outcome and rules.check_outcome(state) is not None)
            or mode != "4P"
            or "environment" not in state
        ):
            return
        cfg = environment.get_env_config(difficulty)
        abs_target = base_ms + target_rel_ms
        # Step analytically event-by-event so each derived event captures exact post-event state
        while True:
            if respect_outcome and rules.check_outcome(state) is not None:
                break
            next_ev_abs = environment.next_event_ms(state["environment"], cfg)
            if next_ev_abs is None or next_ev_abs > abs_target:
                break
            state, ev_batch = environment.settle(state, cfg, next_ev_abs)
            if not ev_batch:
                break
            for dev in ev_batch:
                rel_t = max(0, int(dev["at_ms"]) - base_ms)
                norm_dev = dict(dev)
                norm_dev["rel_at_ms"] = rel_t
                generated_derived.append(norm_dev)
                unlogged_snapshots.append(
                    {
                        "action_type": dev["type"],
                        "at_ms": rel_t,
                        "payload": dict(dev),
                        "result": {"at_ms": dev["at_ms"]},
                        "state": copy.deepcopy(state),
                        "strikes": int(state.get("strikes", 0)),
                        "deadline_ms": expires_ms,
                    }
                )

    def _record_frame(
        *,
        seq: int | None,
        rel_at_ms: int,
        event_class: str,
        role: str,
        action_type: str,
        payload: dict[str, Any],
        result: dict[str, Any],
        frame_status: str,
        snapshot_state: dict[str, Any],
        deadline_at_frame: int,
    ) -> None:
        frame_i = len(frames)
        if frame_i % CHECKPOINT_INTERVAL == 0:
            checkpoints[frame_i] = copy.deepcopy(snapshot_state)
        replay_steps.append(
            {
                "i": frame_i,
                "seq": seq,
                "at_ms": rel_at_ms,
                "action_type": action_type,
                "state": (
                    copy.deepcopy(snapshot_state)
                    if frame_i % CHECKPOINT_INTERVAL == 0
                    or seq is None
                    or event_class != CLASS_INPUT
                    else None
                ),
                "role": role,
                "payload": copy.deepcopy(payload),
                "class": event_class,
                "ended_status": frame_status,
            }
        )
        views = _project_for_frame(
            snapshot_state,
            roles,
            prev_views,
            frame_index=frame_i,
            status=frame_status,
            base_ms=base_ms,
            rel_at_ms=rel_at_ms,
        )
        frames.append(
            {
                "i": frame_i,
                "seq": seq,
                "at_ms": rel_at_ms,
                "tag": derive_event_tag(action_type, payload, result),
                "class": event_class,
                "event": {
                    "role": role,
                    "action_type": action_type,
                    "payload": copy.deepcopy(payload),
                    "result": copy.deepcopy(result),
                    "summary": event_summary(role, action_type, payload, result),
                },
                "views": views,
                "deadline_ms": deadline_at_frame,
                "strikes": int(snapshot_state.get("strikes", 0)),
                "progress": copy.deepcopy(
                    snapshot_state.get("progress", {"solved": 0, "required": 2})
                ),
            }
        )

    for ev in ordered:
        rel_ms = ev.eff_at_ms
        last_rel_ms = max(last_rel_ms, rel_ms)
        if ended:
            problems.append(
                ReplayProblem(
                    code="event_after_game_ended",
                    message=f"Event seq={ev.seq} ({ev.action_type}) appears after game_ended.",
                    seq=ev.seq,
                    at_ms=rel_ms,
                )
            )
            break

        if ev.event_class == CLASS_INPUT:
            _collect_prepare(rel_ms)
            abs_ms = base_ms + rel_ms
            ctx = ActionContext(
                now_ms=abs_ms,
                started_ms=base_ms,
                mode=mode,
                difficulty=difficulty,
            )
            action_name = canonical_action_name(ev.action_type)
            prev_strikes = int(state.get("strikes", 0))
            prev_ext_s = int(state.get("meta", {}).get("extended_seconds", 0))
            state_before_input = copy.deepcopy(state)

            try:
                allowed = rules.can_perform(ev.role, action_name, state, ctx=ctx)
                if not allowed:
                    raise RuleError(
                        f"Role '{ev.role}' cannot perform '{action_name}'.",
                        code="not_allowed",
                    )
                rules.validate_payload(action_name, ev.payload, ctx=ctx)
                new_state, recomputed_fb = rules.apply(
                    ev.role,
                    action_name,
                    ev.payload,
                    state,
                    ctx=ctx,
                )
            except RuleError as exc:
                problems.append(
                    ReplayProblem(
                        code="action_rejected_on_replay",
                        message=f"Action seq={ev.seq} ({ev.action_type}) rejected: {exc}",
                        seq=ev.seq,
                        at_ms=rel_ms,
                        details={"error_code": exc.code},
                    )
                )
                # Best-effort continuation without crashing
                _record_frame(
                    seq=ev.seq,
                    rel_at_ms=rel_ms,
                    event_class=CLASS_INPUT,
                    role=ev.role,
                    action_type=ev.action_type,
                    payload=ev.payload,
                    result=ev.result,
                    frame_status="ACTIVE",
                    snapshot_state=state_before_input,
                    deadline_at_frame=expires_ms,
                )
                continue

            logged_cmp = {
                k: v for k, v in ev.result.items() if k not in ("client_seq", "applied_s")
            }
            if canonical_json(logged_cmp) != canonical_json(recomputed_fb):
                problems.append(
                    ReplayProblem(
                        code="feedback_mismatch",
                        message=(
                            f"Action seq={ev.seq} ({ev.action_type}) feedback mismatch "
                            f"between log and deterministic replay."
                        ),
                        seq=ev.seq,
                        at_ms=rel_ms,
                        details={"expected": recomputed_fb, "logged": logged_cmp},
                    )
                )

            if action_name == "override":
                bonus_s = int(recomputed_fb.get("bonus_s", 0))
                expected_applied_s = min(bonus_s, max(0, max_ext_seconds - prev_ext_s))
                pending_override_checks.append(
                    {
                        "seq": ev.seq,
                        "at_ms": rel_ms,
                        "expected_delta_ms": expected_applied_s * 1000,
                        "applied_s": expected_applied_s,
                    }
                )

            state = new_state
            _collect_prepare(rel_ms, respect_outcome=False)

            new_strikes = int(state.get("strikes", 0))
            if new_strikes > prev_strikes and strike_penalty_seconds > 0:
                expected_penalty_ms = -min(
                    max(0, expires_ms - rel_ms),
                    strike_penalty_seconds * 1000,
                )
                pending_strike_penalty_checks.append(
                    {
                        "seq": ev.seq,
                        "at_ms": rel_ms,
                        "expected_delta_ms": expected_penalty_ms,
                    }
                )

            _record_frame(
                seq=ev.seq,
                rel_at_ms=rel_ms,
                event_class=CLASS_INPUT,
                role=ev.role,
                action_type=ev.action_type,
                payload=ev.payload,
                result=ev.result,
                frame_status="ACTIVE",
                snapshot_state=state,
                deadline_at_frame=expires_ms,
            )

        elif ev.event_class == CLASS_DERIVED:
            _collect_prepare(rel_ms)
            logged_derived.append(ev)
            _record_frame(
                seq=ev.seq,
                rel_at_ms=rel_ms,
                event_class=CLASS_DERIVED,
                role=ev.role,
                action_type=ev.action_type,
                payload=ev.payload,
                result=ev.result,
                frame_status="ACTIVE",
                snapshot_state=state,
                deadline_at_frame=expires_ms,
            )

        elif ev.event_class == CLASS_RECORDED:
            if ev.action_type == "game_started":
                _record_frame(
                    seq=ev.seq,
                    rel_at_ms=rel_ms,
                    event_class=CLASS_RECORDED,
                    role=ev.role,
                    action_type=ev.action_type,
                    payload=ev.payload,
                    result=ev.result,
                    frame_status="ACTIVE",
                    snapshot_state=state,
                    deadline_at_frame=expires_ms,
                )
            elif ev.action_type == "deadline_extended":
                _collect_prepare(rel_ms)
                delta_ms = int(
                    (ev.payload.get("delta_ms") or 0)
                    if "delta_ms" in ev.payload
                    else int(ev.payload.get("seconds", 0)) * 1000
                )
                applied_s = int(ev.payload.get("seconds", max(0, delta_ms // 1000)))
                expected_new_expires = expires_ms + delta_ms
                logged_expires = ev.payload.get("expires_ms")
                if logged_expires is not None and int(logged_expires) != expected_new_expires:
                    problems.append(
                        ReplayProblem(
                            code="deadline_mismatch",
                            message=(
                                f"deadline_extended seq={ev.seq} expires_ms={logged_expires} "
                                f"!= expected {expected_new_expires}."
                            ),
                            seq=ev.seq,
                            at_ms=rel_ms,
                        )
                    )
                expires_ms = (
                    int(logged_expires) if logged_expires is not None else expected_new_expires
                )
                deadline_segments.append({"from_ms": rel_ms, "to_ms": expires_ms})

                meta_block = state.setdefault("meta", {})
                meta_block["extended_seconds"] = (
                    int(meta_block.get("extended_seconds", 0)) + applied_s
                )

                if ev.payload.get("reason") == "override":
                    match_idx = next(
                        (
                            idx
                            for idx, chk in enumerate(pending_override_checks)
                            if chk["at_ms"] == rel_ms
                        ),
                        None,
                    )
                    if match_idx is None:
                        problems.append(
                            ReplayProblem(
                                code="deadline_mismatch",
                                message=(
                                    f"deadline_extended (reason=override) seq={ev.seq} "
                                    "lacks matching override."
                                ),
                                seq=ev.seq,
                                at_ms=rel_ms,
                            )
                        )
                    else:
                        chk = pending_override_checks.pop(match_idx)
                        matched_override_seqs.add(ev.seq)
                        if delta_ms != chk["expected_delta_ms"]:
                            problems.append(
                                ReplayProblem(
                                    code="deadline_mismatch",
                                    message=(
                                        f"override deadline delta_ms={delta_ms} != configured "
                                        f"{chk['expected_delta_ms']}."
                                    ),
                                    seq=ev.seq,
                                    at_ms=rel_ms,
                                )
                            )

                _record_frame(
                    seq=ev.seq,
                    rel_at_ms=rel_ms,
                    event_class=CLASS_RECORDED,
                    role=ev.role,
                    action_type=ev.action_type,
                    payload=ev.payload,
                    result=ev.result,
                    frame_status="ACTIVE",
                    snapshot_state=state,
                    deadline_at_frame=expires_ms,
                )
            elif ev.action_type == "deadline_shortened":
                _collect_prepare(rel_ms)
                delta_ms = int(
                    (ev.payload.get("delta_ms") or 0)
                    if "delta_ms" in ev.payload
                    else -int(ev.payload.get("seconds", 0)) * 1000
                )
                expected_new_expires = max(rel_ms, expires_ms + delta_ms)
                logged_expires = ev.payload.get("expires_ms")
                if logged_expires is not None and int(logged_expires) != expected_new_expires:
                    problems.append(
                        ReplayProblem(
                            code="deadline_mismatch",
                            message=(
                                f"deadline_shortened seq={ev.seq} expires_ms={logged_expires} "
                                f"!= expected {expected_new_expires}."
                            ),
                            seq=ev.seq,
                            at_ms=rel_ms,
                        )
                    )
                expires_ms = (
                    int(logged_expires) if logged_expires is not None else expected_new_expires
                )
                deadline_segments.append({"from_ms": rel_ms, "to_ms": expires_ms})

                if ev.payload.get("reason") == "strike":
                    match_idx = next(
                        (
                            idx
                            for idx, chk in enumerate(pending_strike_penalty_checks)
                            if chk["at_ms"] == rel_ms
                        ),
                        None,
                    )
                    if match_idx is None:
                        problems.append(
                            ReplayProblem(
                                code="deadline_mismatch",
                                message=(
                                    f"deadline_shortened (reason=strike) seq={ev.seq} "
                                    "has no matching strike."
                                ),
                                seq=ev.seq,
                                at_ms=rel_ms,
                            )
                        )
                    else:
                        chk = pending_strike_penalty_checks.pop(match_idx)
                        matched_strike_penalty_seqs.add(ev.seq)
                        if delta_ms != chk["expected_delta_ms"]:
                            problems.append(
                                ReplayProblem(
                                    code="deadline_mismatch",
                                    message=(
                                        f"strike penalty delta_ms={delta_ms} != expected "
                                        f"{chk['expected_delta_ms']}."
                                    ),
                                    seq=ev.seq,
                                    at_ms=rel_ms,
                                )
                            )

                _record_frame(
                    seq=ev.seq,
                    rel_at_ms=rel_ms,
                    event_class=CLASS_RECORDED,
                    role=ev.role,
                    action_type=ev.action_type,
                    payload=ev.payload,
                    result=ev.result,
                    frame_status="ACTIVE",
                    snapshot_state=state,
                    deadline_at_frame=expires_ms,
                )
            elif ev.action_type in ("game_ended", "game_expired"):
                ended_result = ev.payload.get("result") or ev.result.get("result")
                ended_reason = ev.payload.get("reason") or ev.result.get("reason")
                settle_target = min(rel_ms, expires_ms) if ended_reason == "timeout" else rel_ms
                _collect_prepare(settle_target)
                ended = True
                if isinstance(state.get("environment"), dict):
                    state["environment"]["next_event_ms"] = None

                # Ensure WON/LOST outcome matches state when determinable
                outcome_from_state = rules.check_outcome(state)
                if ended_result == "WON" and outcome_from_state != "WON":
                    problems.append(
                        ReplayProblem(
                            code="status_mismatch",
                            message="game_ended reports WON, but puzzle state is not solved.",
                            seq=ev.seq,
                            at_ms=rel_ms,
                        )
                    )
                if ended_reason == "strikes" and outcome_from_state != "LOST":
                    problems.append(
                        ReplayProblem(
                            code="reason_mismatch",
                            message="game_ended reason='strikes', but strikes < max_strikes.",
                            seq=ev.seq,
                            at_ms=rel_ms,
                        )
                    )

                final_frame_status = str(ended_result or meta["status"] or "LOST")
                _record_frame(
                    seq=ev.seq,
                    rel_at_ms=rel_ms,
                    event_class=CLASS_RECORDED,
                    role=ev.role,
                    action_type=ev.action_type,
                    payload=ev.payload,
                    result=ev.result,
                    frame_status=final_frame_status,
                    snapshot_state=state,
                    deadline_at_frame=expires_ms,
                )

    # Settle up to final end time if game ended without settling pending overheats
    if not ended:
        _collect_prepare(last_rel_ms)

    # Check unresolved causal deadline obligations
    for chk in pending_override_checks:
        problems.append(
            ReplayProblem(
                code="deadline_mismatch",
                message=(
                    f"override action seq={chk['seq']} missing matching deadline_extended event."
                ),
                seq=chk["seq"],
                at_ms=chk["at_ms"],
            )
        )
    for chk in pending_strike_penalty_checks:
        problems.append(
            ReplayProblem(
                code="deadline_mismatch",
                message=(
                    f"Strike action seq={chk['seq']} missing matching "
                    f"deadline_shortened penalty ({strike_penalty_seconds}s)."
                ),
                seq=chk["seq"],
                at_ms=chk["at_ms"],
            )
        )

    # Multiset compare derived events: generated vs logged
    gen_counter: Counter[tuple[str, int]] = Counter(
        (d["type"], int(d["rel_at_ms"])) for d in generated_derived
    )
    log_counter: Counter[tuple[str, int]] = Counter(
        (e.action_type, int(e.eff_at_ms)) for e in logged_derived
    )

    missing_counter = gen_counter - log_counter
    extra_counter = log_counter - gen_counter

    for (atype, at_ms), count in missing_counter.items():
        for _ in range(count):
            problems.append(
                ReplayProblem(
                    code="derived_missing_in_log",
                    message=f"Derived event '{atype}' at at_ms={at_ms} missing from log.",
                    at_ms=at_ms,
                    details={"action_type": atype},
                )
            )

    for (atype, at_ms), count in extra_counter.items():
        for _ in range(count):
            problems.append(
                ReplayProblem(
                    code="derived_extra_in_log",
                    message=(
                        f"Logged derived event '{atype}' at at_ms={at_ms} "
                        "not produced by engine."
                    ),
                    at_ms=at_ms,
                    details={"action_type": atype},
                )
            )

    # Produce synthetic frames for any generated derived event without a logged counterpart
    if missing_counter:
        remaining_logged = Counter((e.action_type, int(e.eff_at_ms)) for e in logged_derived)
        extra_frames: list[dict[str, Any]] = []
        for snap in unlogged_snapshots:
            key = (snap["action_type"], snap["at_ms"])
            if remaining_logged[key] > 0:
                remaining_logged[key] -= 1
                continue
            extra_frames.append(snap)

        for snap in extra_frames:
            insert_at = len(frames)
            for idx, f in enumerate(frames):
                if f["at_ms"] > snap["at_ms"]:
                    insert_at = idx
                    break
            snap_state = snap["state"]
            full_views = _project_all_views(
                snap_state,
                roles,
                status="ACTIVE",
                base_ms=base_ms,
                rel_at_ms=snap["at_ms"],
            )
            syn_frame = {
                "i": insert_at,
                "seq": None,
                "at_ms": snap["at_ms"],
                "tag": derive_event_tag(snap["action_type"], snap["payload"], snap["result"]),
                "class": CLASS_DERIVED,
                "event": {
                    "role": "",
                    "action_type": snap["action_type"],
                    "payload": copy.deepcopy(snap["payload"]),
                    "result": copy.deepcopy(snap["result"]),
                    "summary": event_summary(
                        "", snap["action_type"], snap["payload"], snap["result"]
                    ),
                },
                "views": full_views,
                "deadline_ms": snap["deadline_ms"],
                "strikes": snap["strikes"],
                "progress": copy.deepcopy(snap_state.get("progress", {"solved": 0, "required": 2})),
            }
            frames.insert(insert_at, syn_frame)
            replay_steps.insert(
                insert_at,
                {
                    "i": insert_at,
                    "seq": None,
                    "at_ms": snap["at_ms"],
                    "action_type": snap["action_type"],
                    "state": copy.deepcopy(snap_state),
                    "role": "",
                    "payload": copy.deepcopy(snap["payload"]),
                    "class": CLASS_DERIVED,
                    "ended_status": "ACTIVE",
                },
            )
            checkpoints.clear()
            # Rebuild sequential indices and full view deltas cleanly when unlogged derived inserted
            rebuilt_prev: dict[str, dict[str, Any]] = {}
            for new_i, (frm, step_r) in enumerate(zip(frames, replay_steps, strict=True)):
                frm["i"] = new_i
                step_r["i"] = new_i
                step_state = step_r.get("state")
                if step_state is not None and new_i % CHECKPOINT_INTERVAL == 0:
                    checkpoints[new_i] = copy.deepcopy(step_state)
                if new_i == 0:
                    for r in roles:
                        if r in frm["views"]:
                            rebuilt_prev[r] = copy.deepcopy(frm["views"][r])
                else:
                    cleaned: dict[str, dict[str, Any]] = {}
                    for r, v in frm["views"].items():
                        if r not in rebuilt_prev or canonical_json(v) != canonical_json(
                            rebuilt_prev[r]
                        ):
                            cleaned[r] = v
                            rebuilt_prev[r] = copy.deepcopy(v)
                    frm["views"] = cleaned

    # Compare final_state with stored GameSession.world_state when provided
    expected_world_state = meta.get("world_state")
    if isinstance(expected_world_state, dict) and expected_world_state:
        if canonical_json(state) != canonical_json(expected_world_state):
            problems.append(
                ReplayProblem(
                    code="final_state_mismatch",
                    message="Replayed final_state differs from stored GameSession.world_state.",
                )
            )

    if meta.get("status") in ("WON", "LOST"):
        if not ended:
            problems.append(
                ReplayProblem(
                    code="missing_game_ended",
                    message="Finished session has no game_ended event.",
                )
            )
        elif ended_result != meta["status"]:
            problems.append(
                ReplayProblem(
                    code="status_mismatch",
                    message=(
                        f"game_ended result='{ended_result}' != session.status='{meta['status']}'."
                    ),
                )
            )

    return ReplayResult(
        frames=frames,
        final_state=state,
        deadline_segments=deadline_segments,
        problems=problems,
        derived_events=[
            {"type": d["type"], "at_ms": d["rel_at_ms"], "raw_at_ms": d["at_ms"]}
            for d in generated_derived
        ],
        status=ended_result or meta.get("status"),
        reason=ended_reason,
        base_ms=base_ms,
        _checkpoints=checkpoints,
        _replay_steps=replay_steps,
    )


def frame_state(result: ReplayResult, i: int) -> dict[str, Any]:
    """Return a deep copy of the full authoritative `world_state` (with secrets) at frame `i`."""
    if i < 0 or i >= len(result.frames):
        raise IndexError(f"Frame index {i} out of range [0, {len(result.frames)}).")
    if i in result._checkpoints:
        return copy.deepcopy(result._checkpoints[i])

    # Walk backward to nearest stored checkpoint or step snapshot
    start_idx = i
    state: dict[str, Any] | None = None
    for idx in range(i, -1, -1):
        if idx in result._checkpoints:
            state = copy.deepcopy(result._checkpoints[idx])
            start_idx = idx
            break
        if idx < len(result._replay_steps) and result._replay_steps[idx].get("state") is not None:
            state = copy.deepcopy(result._replay_steps[idx]["state"])
            start_idx = idx
            break

    if state is None:
        return copy.deepcopy(result.final_state)

    mode = state.get("meta", {}).get("mode", "3P")
    difficulty = state.get("meta", {}).get("difficulty", "normal")
    base_ms = result.base_ms

    for idx in range(start_idx + 1, i + 1):
        step = result._replay_steps[idx]
        if step.get("state") is not None:
            state = copy.deepcopy(step["state"])
            continue
        rel_ms = int(step["at_ms"])
        abs_ms = base_ms + rel_ms
        ctx = ActionContext(now_ms=abs_ms, started_ms=base_ms, mode=mode, difficulty=difficulty)
        state, _ = rules.prepare(state, ctx)
        if step["class"] == CLASS_INPUT:
            action_name = canonical_action_name(step["action_type"])
            try:
                state, _ = rules.apply(step["role"], action_name, step["payload"], state, ctx=ctx)
            except RuleError:
                pass
            state, _ = rules.prepare(state, ctx)
        elif step["action_type"] == "deadline_extended":
            applied_s = int(
                step["payload"].get(
                    "seconds", max(0, int(step["payload"].get("delta_ms", 0)) // 1000)
                )
            )
            state.setdefault("meta", {})["extended_seconds"] = (
                int(state.get("meta", {}).get("extended_seconds", 0)) + applied_s
            )

    return state


def verify_replay(
    session: Any,
    events: list[Any],
    initial_state: dict[str, Any] | None = None,
) -> VerificationReport:
    """Run all 4 independent verification checks (chain, replay, final_state, regeneration)."""
    resolved_initial = (
        initial_state
        if initial_state is not None
        else _get_attr_or_key(session, "initial_state", None)
    )
    meta = _extract_meta(session, resolved_initial)
    base_ms = int((resolved_initial or {}).get("environment", {}).get("heat", {}).get("at_ms", 0))
    seq_sorted = _normalize_events(events, base_ms)

    chain_problems: list[ReplayProblem] = []
    chain_ok = True

    if seq_sorted:
        seqs = [e.seq for e in seq_sorted]
        seen: set[int] = set()
        for e in seq_sorted:
            if e.seq in seen:
                chain_ok = False
                chain_problems.append(
                    ReplayProblem(
                        code="seq_duplicate",
                        message=f"Duplicate event sequence number seq={e.seq}.",
                        seq=e.seq,
                    )
                )
            seen.add(e.seq)
        expected_seq = 1
        for e in seq_sorted:
            if e.seq == expected_seq:
                expected_seq += 1
            elif e.seq > expected_seq:
                chain_ok = False
                chain_problems.append(
                    ReplayProblem(
                        code="seq_gap",
                        message=(
                            f"Missing sequence number(s) before seq={e.seq} "
                            f"(expected {expected_seq})."
                        ),
                        seq=e.seq,
                    )
                )
                expected_seq = e.seq + 1

        prev_expected = GENESIS_HASH
        for idx, e in enumerate(seq_sorted):
            if e.prev_hash != prev_expected:
                chain_ok = False
                chain_problems.append(
                    ReplayProblem(
                        code="chain_broken",
                        message=f"Event seq={e.seq} prev_hash does not match prior event hash.",
                        seq=e.seq,
                    )
                )
            expected_hash = sha256_hex(
                prev_expected
                + canonical_json(
                    {
                        "seq": e.seq,
                        "role": e.role,
                        "action_type": e.action_type,
                        "payload": e.payload,
                        "result": e.result,
                        "at_ms": e.raw_at_ms,
                    }
                )
            )
            if e.hash != expected_hash:
                chain_ok = False
                chain_problems.append(
                    ReplayProblem(
                        code="chain_broken",
                        message=(
                            f"Event seq={e.seq} hash mismatch "
                            "(payload, result, or timestamp altered)."
                        ),
                        seq=e.seq,
                    )
                )
            prev_expected = e.hash if e.hash else expected_hash
            if idx == 0 and not seqs:
                break
        head_hash = seq_sorted[-1].hash or prev_expected
    else:
        head_hash = GENESIS_HASH
        if meta.get("status") in ("WON", "LOST"):
            chain_ok = False
            chain_problems.append(
                ReplayProblem(
                    code="chain_broken",
                    message="Finished session has zero logged events.",
                )
            )

    replay_res = replay(session, resolved_initial, events)
    stored_ws = meta.get("world_state")
    if isinstance(stored_ws, dict) and stored_ws and resolved_initial:
        final_match = canonical_json(replay_res.final_state) == canonical_json(stored_ws)
    elif not resolved_initial:
        final_match = False
    else:
        final_match = True

    all_problems = [*chain_problems, *replay_res.problems]
    replay_ok = len(replay_res.problems) == 0 and final_match

    # Informational regeneration check
    final_seed = meta.get("final_seed")
    current_ver = str(getattr(settings, "ENGINE_VERSION", "1"))
    if not resolved_initial or final_seed is None or meta["engine_version"] != current_ver:
        regeneration = "skipped"
    else:
        regen = generate_state(int(final_seed), mode=meta["mode"], difficulty=meta["difficulty"])
        regen["meta"]["seed"] = (resolved_initial.get("meta") or {}).get("seed", final_seed)
        regen["meta"]["attempts"] = (resolved_initial.get("meta") or {}).get("attempts", 1)
        if meta["mode"] == "4P" and "environment" in regen and "environment" in resolved_initial:
            cfg = environment.get_env_config(meta["difficulty"])
            regen["environment"]["heat"]["at_ms"] = resolved_initial["environment"]["heat"]["at_ms"]
            regen["environment"]["next_event_ms"] = environment.next_event_ms(
                regen["environment"],
                cfg,
            )
        regeneration = (
            "match" if canonical_json(regen) == canonical_json(resolved_initial) else "drift"
        )

    return VerificationReport(
        chain="verified" if chain_ok else "broken",
        replay="verified" if replay_ok else "failed",
        final_state="match" if final_match else "mismatch",
        regeneration=regeneration,
        problems=[p.to_dict() for p in all_problems],
        events=len(seq_sorted),
        head_hash=head_hash,
    )
