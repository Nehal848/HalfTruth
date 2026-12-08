# Generated Database Schema (`apps/*`)

> Auto-generated from Django model metadata.

## `game.GameEventLog` (table `game_gameeventlog`)

| Field | Type | Null | Indexed / Unique |
|---|---|---|---|
| `id` | `BigAutoField` | no | unique |
| `session` | `ForeignKey` | no | index |
| `seq` | `PositiveIntegerField` | no | - |
| `role` | `CharField` | no | - |
| `action_type` | `CharField` | no | - |
| `payload` | `JSONField` | no | - |
| `result` | `JSONField` | no | - |
| `at_ms` | `PositiveIntegerField` | yes | - |
| `prev_hash` | `CharField` | no | - |
| `hash` | `CharField` | no | - |
| `created_at` | `DateTimeField` | no | - |

## `game.GameSession` (table `game_gamesession`)

| Field | Type | Null | Indexed / Unique |
|---|---|---|---|
| `participants` | `ForeignKey` | yes | - |
| `events` | `ForeignKey` | yes | - |
| `generation_jobs` | `ForeignKey` | yes | - |
| `id` | `UUIDField` | no | unique |
| `room_code` | `CharField` | no | unique |
| `mode` | `CharField` | no | - |
| `status` | `CharField` | no | - |
| `mission_type` | `CharField` | no | - |
| `topic_id` | `CharField` | no | - |
| `topic_label` | `CharField` | no | - |
| `quiz_rounds` | `PositiveSmallIntegerField` | no | - |
| `theme_pack` | `JSONField` | no | - |
| `questions` | `JSONField` | no | - |
| `questions_status` | `CharField` | no | - |
| `end_reason` | `CharField` | no | - |
| `seed` | `BigIntegerField` | no | - |
| `world_state` | `JSONField` | no | - |
| `initial_state` | `JSONField` | yes | - |
| `engine_version` | `CharField` | no | - |
| `version` | `PositiveIntegerField` | no | - |
| `host_session_key` | `CharField` | no | - |
| `judge_token` | `CharField` | no | unique |
| `difficulty` | `CharField` | no | - |
| `created_at` | `DateTimeField` | no | - |
| `started_at` | `DateTimeField` | yes | - |
| `expires_at` | `DateTimeField` | yes | - |
| `ended_at` | `DateTimeField` | yes | - |
| `env_next_at` | `DateTimeField` | yes | index |

## `game.GenerationJob` (table `game_generationjob`)

| Field | Type | Null | Indexed / Unique |
|---|---|---|---|
| `id` | `UUIDField` | no | unique |
| `session` | `ForeignKey` | no | index |
| `topic_hash` | `CharField` | no | index |
| `status` | `CharField` | no | - |
| `attempts` | `PositiveSmallIntegerField` | no | - |
| `tokens_in` | `PositiveIntegerField` | no | - |
| `tokens_out` | `PositiveIntegerField` | no | - |
| `error_code` | `CharField` | no | - |
| `created_at` | `DateTimeField` | no | - |
| `finished_at` | `DateTimeField` | yes | - |

## `game.PlayerParticipant` (table `game_playerparticipant`)

| Field | Type | Null | Indexed / Unique |
|---|---|---|---|
| `id` | `BigAutoField` | no | unique |
| `session` | `ForeignKey` | no | index |
| `session_key` | `CharField` | no | - |
| `nickname` | `CharField` | no | - |
| `role` | `CharField` | yes | - |
| `ready` | `BooleanField` | no | - |
| `connected` | `BooleanField` | no | - |
| `last_seen` | `DateTimeField` | no | - |
| `joined_at` | `DateTimeField` | no | - |
