"""Management command to purge a specific room's DB records and cached Redis keys."""

import logging
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.game.metrics import metric_key, spec_key
from apps.game.models import GameSession, PlayerParticipant
from apps.game.presence import conn_key, get_redis_client
from apps.replay.services import REPLAY_CACHE_PREFIX

logger = logging.getLogger("apps.game.purge")


def purge_room_data(room_code: str) -> dict[str, Any]:
    """Delete DB session (+ participants/events via cascade) and clean Redis keys."""
    normalized = room_code.strip().upper()
    if not normalized:
        raise ValueError("Room code cannot be empty.")

    with transaction.atomic():
        session = GameSession.objects.select_for_update().get(room_code=normalized)
        session_id = session.id
        participant_ids = list(
            PlayerParticipant.objects.filter(session=session).values_list("id", flat=True)
        )
        event_count = session.events.count()
        session.delete()

    redis_deleted = 0
    client = None
    try:
        client = get_redis_client()
        direct_keys = [
            spec_key(session_id),
            metric_key(session_id, "ack_ms"),
            metric_key(session_id, "pipeline_ms"),
            metric_key(session_id, "broadcast_ms"),
            *[conn_key(pid) for pid in participant_ids],
        ]
        replay_keys = list(client.scan_iter(match=f"{REPLAY_CACHE_PREFIX}{session_id}:*"))
        all_keys = direct_keys + replay_keys
        if all_keys:
            redis_deleted = int(client.delete(*all_keys))
    except Exception as exc:
        logger.warning("purge_room_redis_error room_code=%s error=%s", normalized, exc)
    finally:
        if client is not None:
            client.close()

    logger.info(
        "room_purged room_code=%s participants=%d events=%d redis_keys=%d",
        normalized,
        len(participant_ids),
        event_count,
        redis_deleted,
    )
    return {
        "room_code": normalized,
        "participants_deleted": len(participant_ids),
        "events_deleted": event_count,
        "redis_keys_deleted": redis_deleted,
    }


class Command(BaseCommand):
    help = "Purge a specific GameSession, its participants/events, and cached Redis keys (GDPR/hygiene)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("room_code", help="6-character room code to delete permanently.")
        parser.add_argument(
            "--yes",
            action="store_true",
            help="Confirm permanent deletion without interactive prompt.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        code = str(options["room_code"]).strip().upper()
        if not options["yes"]:
            raise CommandError("Refusing to purge without --yes flag.")
        try:
            summary = purge_room_data(code)
        except GameSession.DoesNotExist as exc:
            raise CommandError(f"Room '{code}' not found.") from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"Purged room {summary['room_code']} "
                f"(participants={summary['participants_deleted']}, "
                f"events={summary['events_deleted']}, "
                f"redis_keys={summary['redis_keys_deleted']})."
            )
        )
