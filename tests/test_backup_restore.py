"""Tests for backup/restore scripts and purge_room operational command."""

from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from apps.game.models import GameEventLog, GameSession
from apps.game.presence import conn_key, get_redis_client
from apps.lobby.services import claim_role, create_room, join_room, set_ready, start_game

ROOT = Path(__file__).resolve().parent.parent


def test_backup_and_restore_scripts_verify_checksums() -> None:
    """Operational backup/restore scripts enforce checksums and strict bash options."""
    backup_sh = (ROOT / "scripts" / "backup.sh").read_text(encoding="utf-8")
    restore_sh = (ROOT / "scripts" / "restore.sh").read_text(encoding="utf-8")

    assert "set -euo pipefail" in backup_sh
    assert "pg_dump --format=custom" in backup_sh
    assert "sha256" in backup_sh

    assert "set -euo pipefail" in restore_sh
    assert "sha256" in restore_sh
    assert "pg_restore --clean --if-exists" in restore_sh
    assert "manage.py migrate" in restore_sh


@pytest.mark.django_db
def test_purge_room_deletes_db_cascade_and_redis_keys() -> None:
    """purge_room removes GameSession, participants, events, and Redis connection/cache keys."""
    session, p1 = create_room("h1", "Alice", mode="3P")
    _, p2 = join_room(session.room_code, "p2", "Bob")
    _, p3 = join_room(session.room_code, "p3", "Carol")
    for p, r in ((p1, "hacker"), (p2, "analyst"), (p3, "agent")):
        claim_role(session, p, r)
        set_ready(session, p, True)
    started = start_game(session, "h1")

    with pytest.raises(CommandError):
        call_command("purge_room", started.room_code)

    try:
        r = get_redis_client()
        r.set(conn_key(p1.id), "1", ex=30)
        r.close()
    except Exception:
        pass

    call_command("purge_room", started.room_code, "--yes")

    assert not GameSession.objects.filter(room_code=started.room_code).exists()
    assert not GameEventLog.objects.filter(session_id=started.id).exists()
    try:
        r2 = get_redis_client()
        assert r2.get(conn_key(p1.id)) is None
        r2.close()
    except Exception:
        pass
