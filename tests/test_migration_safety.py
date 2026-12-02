"""Database migration forward/rollback and historical data-compatibility tests."""

import pytest
from django.core.management import call_command

from apps.game.models import GameEventLog, GameSession
from apps.replay.engine import verify_replay


@pytest.mark.django_db(transaction=True)
def test_migration_0005_rollback_and_reapply() -> None:
    """Verify Phase 9 index migration rolls back to 0004 and reapplies cleanly with active rows."""
    s = GameSession.objects.create(
        room_code="MIG005",
        mode=GameSession.Mode.THREE_PLAYER,
        difficulty=GameSession.Difficulty.NORMAL,
        status=GameSession.Status.ACTIVE,
        host_session_key="mig-host",
    )
    GameEventLog.append(s, "", "game_started", {"mode": "3P"}, {}, at_ms=0)

    call_command("migrate", "game", "0004", verbosity=0)
    call_command("migrate", "game", verbosity=0)

    s.refresh_from_db()
    rep = verify_replay(s, list(s.events.order_by("seq")), s.initial_state)
    assert rep.chain == "verified"
