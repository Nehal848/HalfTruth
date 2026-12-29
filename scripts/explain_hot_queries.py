"""Run PostgreSQL EXPLAIN (ANALYZE, BUFFERS) on hot HalfTruth queries and report plan types."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from django.db import connection  # noqa: E402
from django.utils import timezone  # noqa: E402

from apps.game.models import GameEventLog, GameSession, PlayerParticipant  # noqa: E402


def main() -> int:
    """Compile hot ORM queries and run EXPLAIN ANALYZE on PostgreSQL."""
    if connection.vendor != "postgresql":
        print(
            f"Skipping EXPLAIN (ANALYZE, BUFFERS): vendor is '{connection.vendor}', need postgresql."
        )
        return 0

    now = timezone.now()
    sample_session = GameSession.objects.order_by("-created_at").first()
    sid = (
        sample_session.id if sample_session is not None else "00000000-0000-0000-0000-000000000000"
    )

    queries = {
        "expiry_sweep": GameSession.objects.filter(
            status=GameSession.Status.ACTIVE,
            expires_at__isnull=False,
            expires_at__lte=now,
        ).order_by("expires_at")[:20],
        "environment_sweep": GameSession.objects.filter(
            status=GameSession.Status.ACTIVE,
            env_next_at__isnull=False,
            env_next_at__lte=now,
        ).order_by("env_next_at")[:20],
        "presence_sweep": PlayerParticipant.objects.filter(
            connected=True,
            last_seen__lt=now,
        ),
        "participant_role_lookup": PlayerParticipant.objects.filter(
            session_id=sid,
            role="hacker",
        ),
        "latest_event_lookup": GameEventLog.objects.filter(session_id=sid).order_by("-seq")[:1],
    }

    with connection.cursor() as cursor:
        cursor.execute("SET enable_seqscan = off;")
        for name, qs in queries.items():
            sql, params = qs.query.get_compiler(using=connection.alias).as_sql()
            print(f"\n=== {name} ===")
            cursor.execute(f"EXPLAIN (ANALYZE, BUFFERS) {sql}", params)
            for (line,) in cursor.fetchall():
                print(line)
        cursor.execute("SET enable_seqscan = on;")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
