# Data Model (Phase 1)

All models live in `apps/game/models.py`.

## `GameSession`

| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | `UUIDField` | `primary_key=True`, `default=uuid4` | Immutable primary key |
| `room_code` | `CharField(6)` | `unique=True`, `db_index=True` | Alphabet `ABCDEFGHJKMNPQRSTUVWXYZ23456789` |
| `mode` | `CharField(2)` | Choices `3P`, `4P`; default `3P` | Determines required roles |
| `status` | `CharField(10)` | Choices `WAITING`, `ACTIVE`, `WON`, `LOST`; default `WAITING` | Lifecycle state |
| `seed` | `BigIntegerField` | Random 63-bit integer | Used for procedural generation (Phase 3) |
| `world_state` | `JSONField` | `default=dict` | Authoritative server state |
| `version` | `PositiveIntegerField` | `default=0` | Monotonic state version |
| `host_session_key` | `CharField(64)` | Required | Django session key of room creator |
| `judge_token` | `CharField(64)` | `unique=True`, `secrets.token_urlsafe(24)` | Spectator auth token |
| `difficulty` | `CharField(10)` | Choices `easy`, `normal`, `hard`; default `normal` | Duration & puzzle scaling |
| `created_at` | `DateTimeField` | `auto_now_add=True` | |
| `started_at` | `DateTimeField` | `null=True`, `blank=True` | Set on `start_game` |
| `expires_at` | `DateTimeField` | `null=True`, `blank=True` | Server-enforced deadline |
| `ended_at` | `DateTimeField` | `null=True`, `blank=True` | Set on `WON` / `LOST` |

## `PlayerParticipant`

| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `session` | `ForeignKey(GameSession)` | `on_delete=CASCADE`, `related_name="participants"` | |
| `session_key` | `CharField(64)` | Required | Guest identity (Django session key) |
| `nickname` | `CharField(24)` | Required | 1-24 characters |
| `role` | `CharField(16)` | Choices `hacker`, `analyst`, `agent`, `coordinator`; `null=True`, `blank=True` | `coordinator` only in `4P` |
| `ready` | `BooleanField` | `default=False` | Reset to `False` on role change |
| `connected` | `BooleanField` | `default=False` | Updated by `LobbyConsumer` |
| `last_seen` | `DateTimeField` | `auto_now=True` | |
| `joined_at` | `DateTimeField` | `auto_now_add=True` | |

**Constraints:**
- `uniq_participant_session_role`: Unique `(session, role)` where `role IS NOT NULL`.
- `uniq_participant_session_key`: Unique `(session, session_key)`.

## `GameEventLog` (Append-Only)

| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `session` | `ForeignKey(GameSession)` | `on_delete=CASCADE`, `related_name="events"` | |
| `seq` | `PositiveIntegerField` | Required | Monotonic per session |
| `role` | `CharField(16)` | `blank=True`, `default=""` | Empty for system events |
| `action_type` | `CharField(64)` | Required | e.g. `game_started`, `game_expired` |
| `payload` | `JSONField` | `default=dict` | |
| `result` | `JSONField` | `default=dict` | |
| `created_at` | `DateTimeField` | `auto_now_add=True` | |

**Constraints & Indexes:**
- `uniq_event_session_seq`: Unique `(session, seq)`.
- `idx_event_session_role`: Index `(session, role)`.

**Append-only enforcement:** `save()` raises `PermissionError` if `pk` already exists; `delete()` and QuerySet `update()`/`delete()` raise `PermissionError`. (Raw SQL can still bypass ORM protections.)
