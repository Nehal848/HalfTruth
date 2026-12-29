"""Database migration forward/rollback and historical data-compatibility tests."""

import pytest
from django.core.management import call_command

from apps.game.models import GameEventLog, GameSession, GenerationJob, PlayerParticipant
from apps.replay.engine import verify_replay


def test_game_model_string_representations() -> None:
    session = GameSession(room_code="MODEL1", mode=GameSession.Mode.THREE_PLAYER)
    participant = PlayerParticipant(session=session, nickname="Alice")
    event = GameEventLog(session=session, seq=1, action_type="joined")
    job = GenerationJob(session=session, status=GenerationJob.Status.QUEUED)

    assert str(session) == "MODEL1 (3P, WAITING)"
    assert str(participant) == "Alice (unassigned) @ MODEL1"
    assert str(event) == "[MODEL1 #1] joined"
    assert str(job) == f"GenJob {job.id} (MODEL1, queued)"


def test_game_event_log_rejects_mutation() -> None:
    with pytest.raises(PermissionError, match="existing rows cannot be updated"):
        GameEventLog(pk=1).save()
    with pytest.raises(PermissionError, match="rows cannot be deleted"):
        GameEventLog().delete()
    with pytest.raises(PermissionError, match="bulk updates are forbidden"):
        GameEventLog.objects.all().update(action_type="changed")
    with pytest.raises(PermissionError, match="bulk deletes are forbidden"):
        GameEventLog.objects.all().delete()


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
