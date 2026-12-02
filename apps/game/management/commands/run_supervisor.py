"""Stateless supervisor loop for expiry, environment settlement, presence, and abandonment."""

import logging
import signal
import time
from datetime import datetime, timedelta
from typing import Any, cast

import redis
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Exists, Max, Min, OuterRef
from django.utils import timezone

from apps.core.prom_metrics import record_supervisor_sweep
from apps.game.broadcast import broadcast_presence
from apps.game.models import GameSession, PlayerParticipant
from apps.game.presence import (
    SUPERVISOR_HEARTBEAT_KEY,
    SUPERVISOR_HEARTBEAT_TTL_SECONDS,
    clear_connection,
    get_redis_client,
)
from apps.game.services import end_game, settle_environment

logger = logging.getLogger("apps.game.supervisor")


def write_heartbeat(now: datetime | None = None) -> None:
    """Publish current epoch ms to Redis with a 10s TTL."""
    current = timezone.now() if now is None else now
    epoch_ms = str(int(current.timestamp() * 1000))
    client = None
    try:
        client = get_redis_client()
        client.set(SUPERVISOR_HEARTBEAT_KEY, epoch_ms, ex=SUPERVISOR_HEARTBEAT_TTL_SECONDS)
    except redis.RedisError as exc:
        logger.warning("supervisor_heartbeat_error error=%s", exc)
    finally:
        if client is not None:
            client.close()


def run_expiry_sweep(now: datetime | None = None, batch_size: int = 20) -> int:
    """End overdue ACTIVE sessions with LOST (timeout) using skip_locked batches."""
    current = timezone.now() if now is None else now
    ended = 0
    with transaction.atomic():
        due_sessions = list(
            GameSession.objects.select_for_update(skip_locked=True)
            .filter(
                status=GameSession.Status.ACTIVE,
                expires_at__isnull=False,
                expires_at__lte=current,
            )
            .order_by("expires_at")[:batch_size]
        )
        for session in due_sessions:
            if end_game(session.id, cast(str, GameSession.Status.LOST), "timeout"):
                ended += 1

    if ended > 0:
        logger.info("supervisor_expiry_sweep ended=%d", ended)
    return ended


def run_environment_sweep(
    now: datetime | None = None,
    batch_size: int = 20,
) -> tuple[int, int]:
    """Settle overdue 4P environment events (`env_next_at <= now`) using skip_locked."""
    current = timezone.now() if now is None else now
    settled_sessions = 0
    events_logged = 0
    ended_games = 0

    with transaction.atomic():
        due_ids = list(
            GameSession.objects.select_for_update(skip_locked=True)
            .filter(
                status=GameSession.Status.ACTIVE,
                env_next_at__isnull=False,
                env_next_at__lte=current,
            )
            .order_by("env_next_at")
            .values_list("id", flat=True)[:batch_size]
        )
        for session_id in due_ids:
            cnt, did_end = settle_environment(session_id, now=current)
            if cnt > 0:
                settled_sessions += 1
                events_logged += cnt
            if did_end:
                ended_games += 1

    if events_logged > 0 or ended_games > 0:
        logger.info(
            "supervisor_env_sweep sessions=%d events=%d ended=%d",
            settled_sessions,
            events_logged,
            ended_games,
        )
    return settled_sessions, events_logged


def _broadcast_presence_for_sessions(session_ids: list[Any], now: datetime) -> None:
    sessions = GameSession.objects.filter(id__in=session_ids).prefetch_related("participants")
    for game_session in sessions:
        broadcast_presence(game_session, now=now)


def run_presence_sweep(now: datetime | None = None) -> int:
    """Flip stale connected=True participants to connected=False and broadcast presence."""
    current = timezone.now() if now is None else now
    cutoff = current - timedelta(seconds=int(settings.PRESENCE_STALE_SECONDS))

    reconciled = 0
    affected_sessions: list[Any] = []
    stale_pids: list[int] = []

    with transaction.atomic():
        stale_participants = list(
            PlayerParticipant.objects.select_for_update(skip_locked=True).filter(
                connected=True,
                last_seen__lt=cutoff,
            )
        )
        if stale_participants:
            stale_pids = [p.id for p in stale_participants]
            affected_sessions = sorted({p.session_id for p in stale_participants}, key=str)
            PlayerParticipant.objects.filter(id__in=stale_pids).update(connected=False)
            reconciled = len(stale_pids)
            transaction.on_commit(
                lambda: _broadcast_presence_for_sessions(affected_sessions, current)
            )

    for pid in stale_pids:
        clear_connection(pid)

    if reconciled > 0:
        logger.info(
            "supervisor_presence_sweep reconciled=%d sessions=%d",
            reconciled,
            len(affected_sessions),
        )
    return reconciled


def run_abandonment_sweep(now: datetime | None = None, batch_size: int = 20) -> int:
    """End ACTIVE sessions where no participant has been connected for GAME_ABANDON_SECONDS."""
    current = timezone.now() if now is None else now
    cutoff = current - timedelta(seconds=int(settings.GAME_ABANDON_SECONDS))

    connected_subquery = PlayerParticipant.objects.filter(
        session=OuterRef("pk"),
        connected=True,
    )
    candidate_ids = list(
        GameSession.objects.filter(status=GameSession.Status.ACTIVE)
        .annotate(
            has_connected=Exists(connected_subquery),
            latest_seen=Max("participants__last_seen"),
        )
        .filter(has_connected=False)
        .filter(latest_seen__lt=cutoff)
        .values_list("id", "started_at")[:batch_size]
    )

    eligible_ids = [
        sid for sid, started_at in candidate_ids if started_at is None or started_at < cutoff
    ]
    if not eligible_ids:
        return 0

    abandoned = 0
    with transaction.atomic():
        locked_sessions = list(
            GameSession.objects.select_for_update(skip_locked=True).filter(
                id__in=eligible_ids,
                status=GameSession.Status.ACTIVE,
            )
        )
        for session in locked_sessions:
            if end_game(session.id, cast(str, GameSession.Status.LOST), "abandoned"):
                abandoned += 1

    if abandoned > 0:
        logger.info("supervisor_abandonment_sweep abandoned=%d", abandoned)
    return abandoned


def compute_sleep_seconds(max_sleep_seconds: float) -> float:
    """Sleep until earliest ACTIVE expiry or env_next_at, clamped cleanly."""
    agg = GameSession.objects.filter(status=GameSession.Status.ACTIVE).aggregate(
        next_expiry=Min("expires_at"),
        next_env=Min("env_next_at"),
    )
    candidates = [dt for dt in (agg["next_expiry"], agg["next_env"]) if dt is not None]
    if not candidates:
        return max(0.05, max_sleep_seconds)
    earliest = min(candidates)
    delta = (earliest - timezone.now()).total_seconds()
    return max(0.05, min(max(0.0, delta), max_sleep_seconds))


class Command(BaseCommand):
    help = "Run the stateless game supervisor loop (expiry, env, presence, abandonment, heartbeat)."

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._stop_requested = False

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--once",
            action="store_true",
            help="Run all sweeps once and exit immediately.",
        )
        parser.add_argument(
            "--interval-ms",
            type=int,
            default=None,
            help="Override max loop sleep interval in milliseconds.",
        )

    def _request_stop(self, signum: int, frame: Any) -> None:
        self._stop_requested = True

    def _safe_run(self, name: str, fn: Any, *args: Any) -> Any:
        t0 = time.perf_counter()
        try:
            return fn(*args)
        except Exception as exc:
            logger.exception("supervisor_sweep_error sweep=%s error=%s", name, exc)
            return None
        finally:
            record_supervisor_sweep(name, time.perf_counter() - t0)

    def handle(self, *args: Any, **options: Any) -> None:
        once: bool = options["once"]
        interval_ms: int | None = options["interval_ms"]
        env_cap_s = max(0.05, float(getattr(settings, "ENV_SWEEP_INTERVAL_MS", 500)) / 1000.0)
        base_max_s = (
            max(0.05, interval_ms / 1000.0)
            if interval_ms is not None
            else float(settings.SUPERVISOR_MAX_SLEEP_SECONDS)
        )
        max_sleep_s = min(base_max_s, env_cap_s) if interval_ms is None else base_max_s

        if not once:
            signal.signal(signal.SIGINT, self._request_stop)
            if hasattr(signal, "SIGTERM"):
                signal.signal(signal.SIGTERM, self._request_stop)

        # Startup: run all sweeps immediately (restart recovery)
        ended_exp = self._safe_run("expiry", run_expiry_sweep) or 0
        env_res = self._safe_run("environment", run_environment_sweep) or (0, 0)
        reconciled = self._safe_run("presence", run_presence_sweep) or 0
        abandoned = self._safe_run("abandonment", run_abandonment_sweep) or 0
        self._safe_run("heartbeat", write_heartbeat)
        logger.info(
            "supervisor_sweep_summary ended=%d env_sessions=%d env_events=%d "
            "presence=%d abandoned=%d",
            ended_exp,
            env_res[0],
            env_res[1],
            reconciled,
            abandoned,
        )

        if once:
            return

        last_presence_at = time.monotonic()
        last_abandon_at = time.monotonic()
        last_heartbeat_at = time.monotonic()

        while not self._stop_requested:
            self._safe_run("expiry", run_expiry_sweep)
            self._safe_run("environment", run_environment_sweep)

            mono = time.monotonic()
            if mono - last_presence_at >= 5.0:
                self._safe_run("presence", run_presence_sweep)
                last_presence_at = mono
            if mono - last_abandon_at >= 10.0:
                self._safe_run("abandonment", run_abandonment_sweep)
                last_abandon_at = mono
            if mono - last_heartbeat_at >= 1.0:
                self._safe_run("heartbeat", write_heartbeat)
                last_heartbeat_at = mono

            if self._stop_requested:
                break

            try:
                sleep_for = compute_sleep_seconds(max_sleep_s)
            except Exception as exc:
                logger.exception("supervisor_sleep_calc_error error=%s", exc)
                sleep_for = max_sleep_s
            time.sleep(sleep_for)
