"""Single transactional action pipeline for HalfTruth gameplay."""

import logging
import time
from dataclasses import dataclass
from typing import Any, cast

from django.conf import settings
from django.db import OperationalError, transaction
from django.utils import timezone

from apps.core.prom_metrics import record_action_metric
from apps.game import environment, rules
from apps.game.broadcast import broadcast_state
from apps.game.metrics import record_latency
from apps.game.models import GameEventLog, GameSession, PlayerParticipant
from apps.game.puzzles.base import ActionContext, RuleError
from apps.game.services import (
    apply_deadline_extension,
    apply_deadline_shortening,
    end_game,
    remaining_ms,
    team_env_event_payload,
)


class ActionError(Exception):
    """Raised when an action fails authentication, expiry, rules, or state checks."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        feedback: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.feedback = feedback


@dataclass
class ActionResult:
    """Result returned to the calling socket/view after processing an action."""

    version: int
    status: str
    outcome: str | None
    feedback: dict[str, Any]
    duplicate: bool = False


_LOG_ACTION_MAP = {
    "set_power": "power_set",
    "toggle_vent": "vent_toggled",
    "override": "override_used",
}


logger = logging.getLogger("apps.game.pipeline")


def _is_lock_or_timeout_error(exc: BaseException) -> bool:
    """Return True when a DB OperationalError represents lock/statement timeout or contention."""
    cause = getattr(exc, "__cause__", None)
    sqlstate = getattr(cause, "sqlstate", None)
    if sqlstate in ("55P03", "57014"):
        return True
    msg = str(exc).lower()
    return (
        "lock timeout" in msg
        or "statement timeout" in msg
        or "canceling statement" in msg
        or "database table is locked" in msg
        or "database is locked" in msg
    )


def _team_event_payload(
    role: str,
    action: str,
    payload: dict[str, Any],
    feedback: dict[str, Any],
) -> dict[str, Any]:
    """Produce a role-safe, number-free (for env) team event summary."""
    if action == "terminal_cmd":
        return {
            "type": "event",
            "kind": action,
            "by": role,
            "summary": "Hacker ran a terminal command",
            "feedback": {},
        }
    if action == "cut_wire":
        return {
            "type": "event",
            "kind": action,
            "by": role,
            "summary": f"Agent cut wire {payload.get('wire_id')}",
            "feedback": feedback,
        }
    if action == "enter_auth":
        return {
            "type": "event",
            "kind": action,
            "by": role,
            "summary": "Agent submitted an authorization code",
            "feedback": feedback,
        }
    if action == "enter_otp":
        return {
            "type": "event",
            "kind": action,
            "by": role,
            "summary": "Agent submitted an OTP code",
            "feedback": feedback,
        }
    if action in ("answer_quiz", "round_submit"):
        rnd = feedback.get("round", "?")
        tot = feedback.get("total_rounds", "?")
        res = (
            "unlocked"
            if feedback.get("result") == "correct"
            else ("retry" if feedback.get("result") == "retry" else "locked")
        )
        return {
            "type": "event",
            "kind": action,
            "by": role,
            "summary": f"Gate Console committed Gate {rnd}/{tot} ({res})",
            "feedback": feedback,
        }
    if action == "round_interact":
        kind = feedback.get("result", "")
        if kind == "pair_locked":
            summary = f"Gate Console locked pair ({feedback.get('locked_count', 0)}/4)"
        elif kind == "pair_wrong":
            summary = "Pair link mismatch"
        elif kind == "order_checked":
            summary = f"Order check: {feedback.get('right_count', 0)}/4 in right spot"
        elif kind == "double_down_toggled":
            summary = "Double Down " + ("ENGAGED" if feedback.get("double_down") else "disengaged")
        else:
            summary = "Squad ready for Gate"
        return {
            "type": "event",
            "kind": action,
            "by": role,
            "summary": summary,
            "feedback": feedback,
        }
    if action == "sync_bonus":
        return {
            "type": "event",
            "kind": action,
            "by": role,
            "summary": "Sync Bonus claimed!",
            "feedback": feedback,
        }
    if action == "time_bank":
        return {
            "type": "event",
            "kind": action,
            "by": role,
            "summary": "Warden added +10s from Time Bank",
            "feedback": feedback,
        }
    if action == "set_power":
        return {
            "type": "event",
            "kind": "power_set",
            "by": role,
            "summary": "Coordinator rerouted power",
            "feedback": {},
        }
    if action == "toggle_vent":
        verb = "opened" if feedback.get("open") else "closed"
        return {
            "type": "event",
            "kind": "vent_toggled",
            "by": role,
            "summary": f"A vent was {verb}",
            "feedback": {},
        }
    if action == "override":
        return {
            "type": "event",
            "kind": "override_used",
            "by": role,
            "summary": "Dead-Man Override engaged",
            "feedback": {},
        }
    if action.startswith("rescue_"):
        from apps.game.rescue.engine import ChallengeEventService

        return {
            "type": "event",
            "kind": action,
            "by": role,
            "summary": ChallengeEventService.summarize_feedback(action, feedback),
            "feedback": feedback,
        }
    return {
        "type": "event",
        "kind": action,
        "by": role,
        "summary": f"{role} performed {action}",
        "feedback": feedback,
    }


def _append_env_events(
    session: GameSession,
    events: list[dict[str, Any]],
    *,
    started_ms: int,
) -> tuple[list[GameEventLog], list[dict[str, Any]]]:
    rows: list[GameEventLog] = []
    team_msgs: list[dict[str, Any]] = []
    for ev in events:
        rel_at_ms = max(0, int(ev["at_ms"]) - started_ms)
        row = GameEventLog.append(
            session=session,
            role="",
            action_type=ev["type"],
            payload=dict(ev),
            result={"at_ms": ev["at_ms"]},
            at_ms=rel_at_ms,
        )
        rows.append(row)
        team_msgs.append(team_env_event_payload(ev))
    return rows, team_msgs


def process_action(
    session_id: Any,
    participant_id: int,
    action: str,
    payload: dict[str, Any],
    client_seq: int | None = None,
) -> ActionResult:
    """Execute one player or coordinator action atomically through rules, log, and projections."""
    t0 = time.perf_counter()
    expired_outcome = False
    deferred_error: ActionError | None = None
    session_mode = "unknown"

    try:
        with transaction.atomic():
            session = GameSession.objects.select_for_update().get(id=session_id)
            session_mode = session.mode
            try:
                participant = PlayerParticipant.objects.get(id=participant_id, session=session)
            except PlayerParticipant.DoesNotExist as exc:
                raise ActionError("not_participant", "Participant not found in session.") from exc

            role = participant.role
            if not role:
                raise ActionError("no_role", "Participant does not hold a role.")

            if session.status != GameSession.Status.ACTIVE:
                raise ActionError("game_not_active", f"Game is {session.status}.")

            now = timezone.now()
            if session.expires_at is not None and now >= session.expires_at:
                end_game(session.id, cast(str, GameSession.Status.LOST), "timeout")
                expired_outcome = True
            else:
                if client_seq is not None:
                    is_dup = GameEventLog.objects.filter(
                        session=session,
                        role=role,
                        result__client_seq=client_seq,
                    ).exists()
                    if is_dup:
                        elapsed_s = time.perf_counter() - t0
                        record_action_metric(session_mode, action, "duplicate", elapsed_s)
                        return ActionResult(
                            version=session.version,
                            status=session.status,
                            outcome=None,
                            feedback={"duplicate": True},
                            duplicate=True,
                        )

                now_ms = environment.dt_to_ms(now)
                started_ms = (
                    environment.dt_to_ms(session.started_at)
                    if session.started_at is not None
                    else now_ms
                )
                action_at_ms = max(0, now_ms - started_ms)
                ctx = ActionContext(
                    now_ms=now_ms,
                    started_ms=started_ms,
                    mode=session.mode,
                    difficulty=session.difficulty,
                )

                # Authorised pipeline hook: settle environment events right before can_perform
                prepared_state, prep_events = rules.prepare(session.world_state, ctx)
                prep_rows, prep_team_events = _append_env_events(
                    session,
                    prep_events,
                    started_ms=started_ms,
                )

                if prep_events and rules.check_outcome(prepared_state) == GameSession.Status.LOST:
                    lost_status = cast(str, GameSession.Status.LOST)
                    session.world_state = prepared_state
                    session.env_next_at = None
                    session.save(update_fields=["world_state", "env_next_at"])
                    end_game(session.id, lost_status, "strikes", broadcast=False)
                    session.refresh_from_db()
                    end_row = session.events.order_by("-seq").first()
                    judge_batch = list(prep_rows)
                    if end_row is not None:
                        judge_batch.append(end_row)
                    prep_rem_ms = remaining_ms(session, now=now)
                    transaction.on_commit(
                        lambda: broadcast_state(
                            session,
                            server_now=now,
                            team_events=prep_team_events,
                            judge_events=judge_batch,
                            rem_ms=prep_rem_ms,
                            end_result=lost_status,
                            end_reason="strikes",
                        )
                    )
                    deferred_error = ActionError(
                        "not_active",
                        "Mission failed due to thermal overheat strikes.",
                    )
                else:
                    if prep_events:
                        session.world_state = prepared_state
                        next_ms = prepared_state.get("environment", {}).get("next_event_ms")
                        session.env_next_at = environment.ms_to_dt(next_ms)

                    try:
                        if not rules.can_perform(role, action, prepared_state, ctx=ctx):
                            raise ActionError(
                                "not_allowed",
                                f"Role '{role}' cannot perform '{action}'.",
                            )
                        new_state, feedback = rules.apply(
                            role,
                            action,
                            payload,
                            prepared_state,
                            ctx=ctx,
                        )
                    except (RuleError, ActionError) as exc:
                        err = (
                            exc
                            if isinstance(exc, ActionError)
                            else ActionError(exc.code, str(exc), feedback=exc.feedback)
                        )
                        if prep_events:
                            session.version += 1
                            session.save(update_fields=["world_state", "version", "env_next_at"])
                            transaction.on_commit(
                                lambda: broadcast_state(
                                    session,
                                    server_now=now,
                                    team_events=prep_team_events,
                                    judge_events=prep_rows,
                                )
                            )
                            deferred_error = err
                        else:
                            raise err from exc

                    if deferred_error is None:
                        override_applied_s: int | None = None
                        if action == "override":
                            max_cap = int(settings.GAME_MAX_TOTAL_EXTENSION_SECONDS)
                            already_extended = int(
                                new_state.get("meta", {}).get("extended_seconds", 0)
                            )
                            allowance = max_cap - already_extended
                            if allowance <= 0 or session.expires_at is None:
                                if prep_events:
                                    session.version += 1
                                    session.save(
                                        update_fields=["world_state", "version", "env_next_at"]
                                    )
                                    transaction.on_commit(
                                        lambda: broadcast_state(
                                            session,
                                            server_now=now,
                                            team_events=prep_team_events,
                                            judge_events=prep_rows,
                                        )
                                    )
                                    deferred_error = ActionError(
                                        "override_used",
                                        "Maximum deadline extension cap already reached.",
                                    )
                                else:
                                    raise ActionError(
                                        "override_used",
                                        "Maximum deadline extension cap already reached.",
                                    )
                            else:
                                override_applied_s = min(int(feedback["bonus_s"]), allowance)
                                feedback = {**feedback, "applied_s": override_applied_s}

                    if deferred_error is None:
                        # Settle if instant action_heat / override_heat crossed overheat threshold
                        new_state, post_events = rules.prepare(new_state, ctx)

                        logged_result = dict(feedback)
                        if client_seq is not None:
                            logged_result["client_seq"] = client_seq

                        log_action_type = (
                            _LOG_ACTION_MAP.get(action, action) if session.mode == "4P" else action
                        )
                        log_payload = dict(payload)
                        if session.mode == "4P":
                            if action == "set_power":
                                log_payload = {
                                    "comms": feedback["comms"],
                                    "vault": feedback["vault"],
                                }
                            elif action == "toggle_vent":
                                log_payload = {
                                    "vent": feedback["vent"],
                                    "open": feedback["open"],
                                }
                            elif action == "override":
                                log_payload = {
                                    "bonus_s": feedback.get("applied_s", feedback["bonus_s"])
                                }
                            log_payload["at_ms"] = now_ms

                        event_row = GameEventLog.append(
                            session=session,
                            role=role,
                            action_type=log_action_type,
                            payload=log_payload,
                            result=logged_result,
                            at_ms=action_at_ms,
                        )

                        ext_event: GameEventLog | None = None
                        if action == "override" and override_applied_s is not None:
                            _, ext_event = apply_deadline_extension(
                                session,
                                override_applied_s,
                                "override",
                                now=now,
                                world_state=new_state,
                                bump_version=False,
                            )
                        elif (
                            action in ("time_bank", "sync_bonus", "rescue_support")
                            and int(feedback.get("bonus_s") or 0) > 0
                            and session.expires_at is not None
                        ):
                            max_cap = int(settings.GAME_MAX_TOTAL_EXTENSION_SECONDS)
                            already_ext = int(new_state.get("meta", {}).get("extended_seconds", 0))
                            allow_s = min(int(feedback["bonus_s"]), max(0, max_cap - already_ext))
                            if allow_s > 0:
                                _, ext_event = apply_deadline_extension(
                                    session,
                                    allow_s,
                                    action,
                                    now=now,
                                    world_state=new_state,
                                    bump_version=False,
                                )

                        penalized = False
                        hint_short_event: GameEventLog | None = None
                        hint_cost_s = int(
                            feedback.get("hint_cost_s") or feedback.get("penalty_s") or 0
                        )
                        if hint_cost_s > 0 and session.expires_at is not None:
                            cost_reason = "hint" if feedback.get("hint_cost_s") else "penalty"
                            _, hint_short_event = apply_deadline_shortening(
                                session,
                                hint_cost_s,
                                reason=cost_reason,
                                now=now,
                            )
                            penalized = True

                        post_rows, post_team_events = _append_env_events(
                            session,
                            post_events,
                            started_ms=started_ms,
                        )

                        prev_strikes = prepared_state.get("strikes", 0)
                        new_strikes = new_state.get("strikes", 0)
                        short_event: GameEventLog | None = None
                        penalty_seconds = int(getattr(settings, "STRIKE_TIME_PENALTY_SECONDS", 0))
                        if new_strikes > prev_strikes and penalty_seconds > 0:
                            _, short_event = apply_deadline_shortening(
                                session,
                                penalty_seconds,
                                reason="strike",
                                now=now,
                            )
                            penalized = True

                        session.world_state = new_state
                        session.version += 1

                        outcome = rules.check_outcome(new_state)
                        end_reason: str | None = None
                        if outcome is not None:
                            session.env_next_at = None
                            if isinstance(new_state.get("environment"), dict):
                                new_state["environment"]["next_event_ms"] = None
                        elif session.mode == "4P" and "environment" in new_state:
                            session.env_next_at = environment.ms_to_dt(
                                new_state["environment"].get("next_event_ms")
                            )
                        session.save(
                            update_fields=["world_state", "version", "expires_at", "env_next_at"]
                        )

                        judge_events = [*prep_rows, event_row]
                        if ext_event is not None:
                            judge_events.append(ext_event)
                        judge_events.extend(post_rows)
                        if hint_short_event is not None:
                            judge_events.append(hint_short_event)
                        if short_event is not None:
                            judge_events.append(short_event)

                        if outcome is not None:
                            if outcome == GameSession.Status.WON:
                                end_reason = "completed"
                            elif new_state["strikes"] < new_state["max_strikes"]:
                                end_reason = "quiz_below_pass"
                            else:
                                end_reason = "strikes"
                            end_game(session.id, outcome, end_reason, broadcast=False)
                            session.refresh_from_db()
                            end_row = session.events.order_by("-seq").first()
                            if end_row is not None and all(
                                e.seq != end_row.seq for e in judge_events
                            ):
                                judge_events.append(end_row)

                        team_events = [
                            *prep_team_events,
                            _team_event_payload(role, action, log_payload, feedback),
                            *post_team_events,
                        ]
                        rem_ms: int | None = (
                            (0 if end_reason == "timeout" else remaining_ms(session, now=now))
                            if (penalized or outcome is not None or ext_event is not None)
                            else None
                        )
                        transaction.on_commit(
                            lambda: broadcast_state(
                                session,
                                server_now=now,
                                team_events=team_events,
                                judge_events=judge_events,
                                rem_ms=rem_ms,
                                end_result=outcome,
                                end_reason=end_reason,
                            )
                        )

                        pipeline_ms = (time.perf_counter() - t0) * 1000.0
                        record_latency(session.id, "pipeline_ms", pipeline_ms)
                        record_action_metric(session_mode, action, "ok", pipeline_ms / 1000.0)
                        return ActionResult(
                            version=session.version,
                            status=session.status,
                            outcome=outcome,
                            feedback=feedback,
                        )
    except ActionError:
        record_action_metric(session_mode, action, "error", time.perf_counter() - t0)
        raise
    except OperationalError as exc:
        if _is_lock_or_timeout_error(exc):
            logger.warning(
                "pipeline_lock_timeout session_id=%s action=%s error=%s",
                session_id,
                action,
                exc,
            )
            record_action_metric(session_mode, action, "error", time.perf_counter() - t0)
            raise ActionError(
                "internal",
                "Server busy — please try again.",
                feedback={"retry": True},
            ) from exc
        record_action_metric(session_mode, action, "error", time.perf_counter() - t0)
        raise

    if deferred_error is not None:
        record_action_metric(session_mode, action, "error", time.perf_counter() - t0)
        raise deferred_error
    if expired_outcome:
        record_action_metric(session_mode, action, "error", time.perf_counter() - t0)
        raise ActionError("time_expired", "Game timer has expired.")
    record_action_metric(session_mode, action, "error", time.perf_counter() - t0)
    raise ActionError("internal", "Unexpected pipeline termination.")


__all__ = [
    "ActionError",
    "ActionResult",
    "end_game",
    "process_action",
]
