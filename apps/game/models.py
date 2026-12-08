"""Core game data models for HalfTruth."""

import json
import secrets
import uuid
from typing import Any

from django.db import models
from django.db.models import Q

from apps.game.canonical import canonical_json, sha256_hex

GENESIS_HASH = "0" * 64


def _default_seed() -> int:
    """Return a random non-negative 63-bit integer seed."""
    return secrets.randbelow(2**63 - 1)


def _default_judge_token() -> str:
    """Return a cryptographically random URL-safe spectator token."""
    return secrets.token_urlsafe(24)


class GameSession(models.Model):
    """Represents a single multiplayer escape-room match."""

    class Mode(models.TextChoices):
        THREE_PLAYER = "3P", "3 Players"
        FOUR_PLAYER = "4P", "4 Players"

    class Status(models.TextChoices):
        WAITING = "WAITING", "Waiting"
        ACTIVE = "ACTIVE", "Active"
        WON = "WON", "Won"
        LOST = "LOST", "Lost"

    class Difficulty(models.TextChoices):
        EASY = "easy", "Easy"
        NORMAL = "normal", "Normal"
        HARD = "hard", "Hard"

    class MissionType(models.TextChoices):
        CLASSIC = "classic", "Classic"
        EDUCATION = "education", "Education"
        SYSTEM_RESCUE = "system_rescue", "Mission: System Rescue"

    class QuestionsStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    room_code = models.CharField(max_length=6, unique=True, db_index=True)
    mode = models.CharField(max_length=2, choices=Mode.choices, default=Mode.THREE_PLAYER)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.WAITING)
    mission_type = models.CharField(
        max_length=16,
        choices=MissionType.choices,
        default=MissionType.CLASSIC,
    )
    topic_id = models.CharField(max_length=32, blank=True, default="")
    topic_label = models.CharField(max_length=40, blank=True, default="")
    quiz_rounds = models.PositiveSmallIntegerField(default=0)
    theme_pack = models.JSONField(default=dict, blank=True)
    questions = models.JSONField(default=list, blank=True)
    questions_status = models.CharField(
        max_length=16,
        choices=QuestionsStatus.choices,
        default=QuestionsStatus.READY,
    )
    end_reason = models.CharField(max_length=32, blank=True, default="")
    seed = models.BigIntegerField(default=_default_seed)
    world_state = models.JSONField(default=dict, blank=True)
    initial_state = models.JSONField(null=True, blank=True)
    engine_version = models.CharField(max_length=16, default="1")
    version = models.PositiveIntegerField(default=0)
    host_session_key = models.CharField(max_length=64)
    judge_token = models.CharField(max_length=64, unique=True, default=_default_judge_token)
    difficulty = models.CharField(
        max_length=10,
        choices=Difficulty.choices,
        default=Difficulty.NORMAL,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    env_next_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "expires_at"], name="idx_session_status_expires"),
            models.Index(fields=["status", "env_next_at"], name="idx_session_status_envnext"),
        ]

    def __str__(self) -> str:
        return f"{self.room_code} ({self.mode}, {self.status})"


class PlayerParticipant(models.Model):
    """A player participating in a GameSession, identified by Django session_key."""

    class Role(models.TextChoices):
        HACKER = "hacker", "Hacker"
        ANALYST = "analyst", "Analyst"
        AGENT = "agent", "Field Agent"
        COORDINATOR = "coordinator", "Coordinator"

    session = models.ForeignKey(
        GameSession,
        on_delete=models.CASCADE,
        related_name="participants",
    )
    session_key = models.CharField(max_length=64)
    nickname = models.CharField(max_length=24)
    role = models.CharField(max_length=16, choices=Role.choices, null=True, blank=True)
    ready = models.BooleanField(default=False)
    connected = models.BooleanField(default=False)
    last_seen = models.DateTimeField(auto_now=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["joined_at"]
        indexes = [
            models.Index(fields=["connected", "last_seen"], name="idx_part_conn_lastseen"),
            models.Index(fields=["session", "role"], name="idx_part_session_role"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "role"],
                condition=Q(role__isnull=False),
                name="uniq_participant_session_role",
            ),
            models.UniqueConstraint(
                fields=["session", "session_key"],
                name="uniq_participant_session_key",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.nickname} ({self.role or 'unassigned'}) @ {self.session.room_code}"


class GameEventLogQuerySet(models.QuerySet):
    """QuerySet that blocks bulk updates and deletes to enforce append-only semantics."""

    def update(self, **kwargs: Any) -> int:
        raise PermissionError("GameEventLog is append-only; bulk updates are forbidden.")

    def delete(self) -> tuple[int, dict[str, int]]:
        raise PermissionError("GameEventLog is append-only; bulk deletes are forbidden.")


class GameEventLogManager(models.Manager.from_queryset(GameEventLogQuerySet)):  # type: ignore[misc]
    """Manager for append-only GameEventLog entries."""


class GameEventLog(models.Model):
    """Append-only event log for a GameSession.

    Note: ORM protections prevent updates/deletes via save(), delete(), and QuerySet
    bulk methods, but raw SQL queries can still bypass these checks.
    """

    session = models.ForeignKey(
        GameSession,
        on_delete=models.CASCADE,
        related_name="events",
    )
    seq = models.PositiveIntegerField()
    role = models.CharField(max_length=16, blank=True, default="")
    action_type = models.CharField(max_length=64)
    payload = models.JSONField(default=dict, blank=True)
    result = models.JSONField(default=dict, blank=True)
    at_ms = models.PositiveIntegerField(null=True, blank=True)
    prev_hash = models.CharField(max_length=64, blank=True, default="")
    hash = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = GameEventLogManager()

    class Meta:
        ordering = ["session", "seq"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "seq"],
                name="uniq_event_session_seq",
            ),
        ]
        indexes = [
            models.Index(fields=["session", "role"], name="idx_event_session_role"),
            models.Index(fields=["session", "-seq"], name="idx_event_session_seq_desc"),
        ]

    def __str__(self) -> str:
        return f"[{self.session.room_code} #{self.seq}] {self.action_type}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.pk is not None:
            raise PermissionError("GameEventLog is append-only; existing rows cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise PermissionError("GameEventLog is append-only; rows cannot be deleted.")

    @classmethod
    def compute_hash(
        cls,
        prev_hash: str,
        *,
        seq: int,
        role: str,
        action_type: str,
        payload: dict[str, Any],
        result: dict[str, Any],
        at_ms: int | None,
    ) -> str:
        """Compute canonical SHA-256 link for an event log entry."""
        body = canonical_json(
            {
                "seq": seq,
                "role": role,
                "action_type": action_type,
                "payload": payload,
                "result": result,
                "at_ms": at_ms,
            }
        )
        return sha256_hex(f"{prev_hash}{body}")

    @classmethod
    def append(
        cls,
        session: GameSession,
        role: str,
        action_type: str,
        payload: dict[str, Any] | None = None,
        result: dict[str, Any] | None = None,
        at_ms: int | None = None,
    ) -> "GameEventLog":
        """Append a new event with monotonic seq, at_ms, and SHA-256 hash chain link.

        Must be called inside a transaction with the GameSession row locked.
        """
        last_row = cls.objects.filter(session=session).order_by("-seq").first()
        next_seq = (last_row.seq + 1) if last_row is not None else 1
        prev_hash = (
            GENESIS_HASH
            if next_seq == 1 or last_row is None or not last_row.hash
            else last_row.hash
        )
        norm_role = role or ""
        norm_payload = json.loads(canonical_json(payload or {})) if payload else {}
        norm_result = json.loads(canonical_json(result or {})) if result else {}
        norm_at_ms = int(at_ms) if at_ms is not None else None
        row_hash = cls.compute_hash(
            prev_hash,
            seq=next_seq,
            role=norm_role,
            action_type=action_type,
            payload=norm_payload,
            result=norm_result,
            at_ms=norm_at_ms,
        )
        return cls.objects.create(
            session=session,
            seq=next_seq,
            role=norm_role,
            action_type=action_type,
            payload=norm_payload,
            result=norm_result,
            at_ms=norm_at_ms,
            prev_hash=prev_hash,
            hash=row_hash,
        )


class GenerationJob(models.Model):
    """Tracks background custom-topic question generation jobs for Education rooms."""

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        GameSession,
        on_delete=models.CASCADE,
        related_name="generation_jobs",
    )
    topic_hash = models.CharField(max_length=64, db_index=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    error_code = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"GenJob {self.id} ({self.session.room_code}, {self.status})"
