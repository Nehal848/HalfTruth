"""Unit, service, concurrency, and cleanup tests for Phase 1."""

import json
import threading
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.db import connections
from django.utils import timezone

from apps.game.models import GameEventLog, GameSession, PlayerParticipant
from apps.lobby.services import (
    ROOM_CODE_ALPHABET,
    CannotStartGame,
    InvalidRole,
    NotHost,
    RoleTaken,
    RoomFull,
    RoomNotFound,
    RoomNotJoinable,
    can_start,
    claim_role,
    create_room,
    generate_room_code,
    join_room,
    lobby_snapshot,
    release_role,
    set_ready,
    start_game,
)


@pytest.mark.django_db
def test_generate_room_code_format_and_collision_retry() -> None:
    """Room code uses allowed alphabet, length 6, and retries on collision."""
    existing, _ = create_room("host-key", "Host")
    code1 = existing.room_code
    assert len(code1) == 6
    assert all(ch in ROOM_CODE_ALPHABET for ch in code1)

    # Force first 6 choices to collide with code1, next 6 to produce a distinct code
    fallback = "AAAAAA" if code1 != "AAAAAA" else "BBBBBB"
    sequence = list(code1) + list(fallback)
    with patch("apps.lobby.services.secrets.choice", side_effect=sequence):
        generated = generate_room_code()
    assert generated == fallback


@pytest.mark.django_db
def test_create_join_reclaim_and_errors() -> None:
    """Test create, case-insensitive join, room full, wrong code, and reclaim."""
    session, host = create_room("host-1", "Alice", mode="3P", difficulty="easy")
    assert host.session_key == "host-1"
    assert session.status == GameSession.Status.WAITING

    with pytest.raises(RoomNotFound):
        join_room("ZZZZZZ", "p2", "Bob")

    _, p2 = join_room(session.room_code.lower(), "p2", "Bob")
    _, p3 = join_room(session.room_code, "p3", "Carol")
    assert p2.nickname == "Bob"
    assert p3.nickname == "Carol"

    with pytest.raises(RoomFull):
        join_room(session.room_code, "p4", "Dave")

    # Reclaim existing participant
    _, reclaimed = join_room(session.room_code, "p2", "Bobby")
    assert reclaimed.id == p2.id
    assert reclaimed.nickname == "Bobby"


@pytest.mark.django_db
def test_join_started_game_stranger_rejected_participant_reclaims() -> None:
    """Strangers cannot join an ACTIVE game, but existing participants can reclaim."""
    session, host = create_room("host-1", "Alice", mode="3P")
    _, p2 = join_room(session.room_code, "p2", "Bob")
    _, p3 = join_room(session.room_code, "p3", "Carol")

    claim_role(session, host, "hacker")
    claim_role(session, p2, "analyst")
    claim_role(session, p3, "agent")
    set_ready(session, host, True)
    set_ready(session, p2, True)
    set_ready(session, p3, True)
    start_game(session, "host-1")

    with pytest.raises(RoomNotJoinable):
        join_room(session.room_code, "stranger", "Eve")

    _, reclaimed = join_room(session.room_code, "p2")
    assert reclaimed.id == p2.id


@pytest.mark.django_db
def test_role_validity_and_release_resets_ready() -> None:
    """Coordinator is rejected in 3P, allowed in 4P; claiming/releasing resets ready."""
    session_3p, host_3p = create_room("h3", "Alice", mode="3P")
    with pytest.raises(InvalidRole):
        claim_role(session_3p, host_3p, "coordinator")

    claim_role(session_3p, host_3p, "hacker")
    p = set_ready(session_3p, host_3p, True)
    assert p.ready is True

    # Switching role resets ready
    p = claim_role(session_3p, p, "analyst")
    assert p.role == "analyst"
    assert p.ready is False

    p = set_ready(session_3p, p, True)
    p = release_role(session_3p, p)
    assert p.role is None
    assert p.ready is False

    session_4p, host_4p = create_room("h4", "Alice", mode="4P")
    p4 = claim_role(session_4p, host_4p, "coordinator")
    assert p4.role == "coordinator"


@pytest.mark.django_db(transaction=True)
def test_concurrent_role_claim_exactly_one_succeeds() -> None:
    """Two threads claiming the same role simultaneously: one succeeds, one gets RoleTaken."""
    session, p1 = create_room("h1", "Alice", mode="3P")
    _, p2 = join_room(session.room_code, "p2", "Bob")

    barrier = threading.Barrier(2)
    results: list[str] = []
    lock = threading.Lock()

    def worker(participant: PlayerParticipant) -> None:
        try:
            barrier.wait(timeout=5)
            claim_role(session, participant, "hacker")
            with lock:
                results.append("ok")
        except RoleTaken:
            with lock:
                results.append("taken")
        finally:
            connections.close_all()

    t1 = threading.Thread(target=worker, args=(p1,))
    t2 = threading.Thread(target=worker, args=(p2,))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    assert sorted(results) == ["ok", "taken"]


@pytest.mark.django_db
def test_can_start_and_start_game_and_event_log_immutability() -> None:
    """Verify can_start conditions, host-only start, double-start guard, and event log."""
    session, host = create_room("host-1", "Alice", mode="3P")
    _, p2 = join_room(session.room_code, "p2", "Bob")
    _, p3 = join_room(session.room_code, "p3", "Carol")

    ok, reasons = can_start(session)
    assert not ok
    assert any("Missing roles" in r for r in reasons)

    claim_role(session, host, "hacker")
    claim_role(session, p2, "analyst")
    claim_role(session, p3, "agent")

    ok, reasons = can_start(session)
    assert not ok
    assert any("ready" in r.lower() for r in reasons)

    set_ready(session, host, True)
    set_ready(session, p2, True)
    set_ready(session, p3, True)

    ok, reasons = can_start(session)
    assert ok and reasons == []

    with pytest.raises(NotHost):
        start_game(session, "p2")

    started = start_game(session, "host-1")
    assert started.status == GameSession.Status.ACTIVE
    assert started.started_at is not None
    assert started.expires_at is not None
    assert started.version == 1
    assert started.seed == started.world_state["meta"]["final_seed"]
    assert set(started.world_state["puzzles"].keys()) == {"wires", "otp"}

    with pytest.raises(CannotStartGame):
        start_game(started, "host-1")

    # Event log checks: seq monotonic & append-only
    events = list(GameEventLog.objects.filter(session=started).order_by("seq"))
    assert len(events) == 1
    assert events[0].seq == 1
    assert events[0].action_type == "game_started"

    with pytest.raises(PermissionError):
        events[0].action_type = "tampered"
        events[0].save()

    with pytest.raises(PermissionError):
        events[0].delete()

    with pytest.raises(PermissionError):
        GameEventLog.objects.filter(session=started).update(action_type="tampered")

    with pytest.raises(PermissionError):
        GameEventLog.objects.filter(session=started).delete()


@pytest.mark.django_db
def test_lobby_snapshot_excludes_secrets() -> None:
    """Snapshot must never expose judge_token, seed, or world_state."""
    session, _ = create_room("host-1", "Alice")
    snap = lobby_snapshot(session)
    serialized = json.dumps(snap)

    assert "judge_token" not in serialized
    assert session.judge_token not in serialized
    assert "world_state" not in serialized
    assert str(session.seed) not in serialized


@pytest.mark.django_db
def test_cleanup_rooms_dry_run_and_real_run() -> None:
    """cleanup_rooms deletes stale WAITING rooms and expires overdue ACTIVE rooms."""
    stale, _ = create_room("stale-h", "Stale")
    GameSession.objects.filter(pk=stale.pk).update(
        created_at=timezone.now() - timedelta(hours=3),
    )

    fresh, _ = create_room("fresh-h", "Fresh")

    overdue, _ = create_room("over-h", "Over")
    GameSession.objects.filter(pk=overdue.pk).update(
        status=GameSession.Status.ACTIVE,
        expires_at=timezone.now() - timedelta(minutes=5),
    )

    call_command("cleanup_rooms", "--dry-run")
    assert GameSession.objects.filter(pk=stale.pk).exists()
    overdue.refresh_from_db()
    assert overdue.status == GameSession.Status.ACTIVE

    call_command("cleanup_rooms")
    assert not GameSession.objects.filter(pk=stale.pk).exists()
    assert GameSession.objects.filter(pk=fresh.pk).exists()
    overdue.refresh_from_db()
    assert overdue.status == GameSession.Status.LOST
    assert overdue.events.filter(
        action_type="game_ended",
        payload__reason="cleanup",
    ).exists()
