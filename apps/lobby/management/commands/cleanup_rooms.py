"""Management command to clean up stale rooms, overdue ACTIVE sessions, and old finished replays."""

import logging
from datetime import timedelta
from typing import Any, cast

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.game.models import GameSession, PlayerParticipant
from apps.game.services import end_game

logger = logging.getLogger("apps.lobby.cleanup")


class Command(BaseCommand):
    help = (
        "Delete stale WAITING rooms with no connected players, "
        "mark expired ACTIVE rooms LOST, and purge finished sessions older than retention."
    )

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report rooms that would be deleted or expired without modifying the database.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        dry_run: bool = options["dry_run"]
        now = timezone.now()

        waiting_cutoff = now - timedelta(seconds=settings.ROOM_CLEANUP_WAITING_MAX_AGE_SECONDS)
        active_cutoff = now - timedelta(seconds=settings.ROOM_CLEANUP_ACTIVE_GRACE_SECONDS)
        retention_days = int(getattr(settings, "FINISHED_SESSION_RETENTION_DAYS", 30))
        finished_cutoff = now - timedelta(days=retention_days)

        connected_subquery = PlayerParticipant.objects.filter(
            session=OuterRef("pk"),
            connected=True,
        )
        stale_waiting_qs = (
            GameSession.objects.filter(
                status=GameSession.Status.WAITING,
                created_at__lt=waiting_cutoff,
            )
            .annotate(has_connected=Exists(connected_subquery))
            .filter(has_connected=False)
        )

        expired_active_qs = GameSession.objects.filter(
            status=GameSession.Status.ACTIVE,
            expires_at__isnull=False,
            expires_at__lt=active_cutoff,
        )

        expired_finished_qs = GameSession.objects.filter(
            status__in=[GameSession.Status.WON, GameSession.Status.LOST]
        ).filter(
            Q(ended_at__lt=finished_cutoff)
            | Q(ended_at__isnull=True, created_at__lt=finished_cutoff)
        )

        stale_codes = list(stale_waiting_qs.values_list("room_code", flat=True))
        expired_ids = list(expired_active_qs.values_list("id", flat=True))
        retention_codes = list(expired_finished_qs.values_list("room_code", flat=True))

        if dry_run:
            self.stdout.write(
                f"[DRY RUN] Would delete {len(stale_codes)} stale WAITING room(s): {stale_codes}"
            )
            self.stdout.write(
                f"[DRY RUN] Would mark {len(expired_ids)} expired ACTIVE room(s) as LOST."
            )
            self.stdout.write(
                f"[DRY RUN] Would delete {len(retention_codes)} finished room(s) older than "
                f"{retention_days} day(s): {retention_codes}"
            )
            return

        deleted_count, _ = stale_waiting_qs.delete()
        retention_deleted_rows, _ = expired_finished_qs.delete()

        expired_count = 0
        for session_id in expired_ids:
            if end_game(session_id, cast(str, GameSession.Status.LOST), "cleanup"):
                expired_count += 1

        logger.info(
            "cleanup_rooms waiting_deleted=%d waiting_rows=%d active_expired=%d "
            "finished_deleted=%d finished_rows=%d retention_days=%d",
            len(stale_codes),
            deleted_count,
            expired_count,
            len(retention_codes),
            retention_deleted_rows,
            retention_days,
        )
        self.stdout.write(
            f"Deleted {len(stale_codes)} stale WAITING room(s) ({deleted_count} DB row(s)); "
            f"marked {expired_count} expired ACTIVE room(s) as LOST; "
            f"purged {len(retention_codes)} finished room(s) older than {retention_days} day(s) "
            f"({retention_deleted_rows} DB row(s))."
        )
