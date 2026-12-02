# WebSocket Protocol Reference

## Game Socket: `ws(s)://<host>/ws/game/<room_code>/`

Authentication uses the Django `session_key` cookie. Fatal close codes:
- `4401`: missing session cookie / unauthenticated.
- `4403`: visitor is not a participant in `<room_code>` or has no claimed `role`.
- `4404`: room `<room_code>` does not exist.

### Client → Server

```json
{"type": "action", "action": "cut_wire", "payload": {"wire_id": 3}, "client_seq": 1}
{"type": "action", "action": "enter_otp", "payload": {"code": "482910"}, "client_seq": 2}
{"type": "action", "action": "terminal_cmd", "payload": {"cmd": "diag"}, "client_seq": 3}
{"type": "ping", "t": 1735000000000}
{"type": "sync"}
```

#### Phase 3 Action Catalog

| Action | Allowed Role | Payload | Notes |
|---|---|---|---|
| `cut_wire` | `agent` | `{"wire_id": <int>}` | Cuts an uncut wire `1..N`. Correct: `disarmed`; wrong: `wrong` (+1 strike). |
| `enter_otp` | `agent` | `{"code": "<digits>"}` | Submits OTP matching `otp_length`. Correct: `accepted`; wrong: `rejected` (+1 strike). |
| `terminal_cmd` | `hacker` | `{"cmd": "diag" \| "scan" \| "help"}` | `diag` reveals `serial`; `scan` reveals `header` + `feed`; private ack only. |

### Server → Client

- **Initial / updated role state (sent per role group `game_<id>_<role>`):**
  ```json
  {
    "type": "state",
    "version": 4,
    "state": {
      "version": 4,
      "status": "ACTIVE",
      "mode": "3P",
      "difficulty": "normal",
      "role": "agent",
      "timing": {"duration_ms": 600000},
      "strikes": 0,
      "max_strikes": 3,
      "progress": {"solved": 1, "required": 2},
      "puzzles": {},
      "private": {},
      "revealed": {}
    }
  }
  ```
- **Private action acknowledgement (sent only to the acting socket; includes `client_seq` when sent):**
  ```json
  {"type": "ack", "action": "terminal_cmd", "version": 2, "client_seq": 3, "feedback": {"cmd": "diag", "serial": "KX-4821"}, "duplicate": false}
  ```
- **Team event summary (sent to `game_<id>`; terminal output is never included):**
  ```json
  {"type": "event", "kind": "terminal_cmd", "by": "hacker", "summary": "Hacker ran a terminal command", "feedback": {}}
  ```
- **Team presence update (`last_seen_age_s` is optional seconds since last ping):**
  ```json
  {"type": "presence", "players": [{"id": 1, "nickname": "Alice", "role": "hacker", "connected": true, "last_seen_age_s": 2, "is_host": true}]}
  ```
- **Clock sync (`server_t` is epoch milliseconds for client skew estimation):** `{"type": "clock", "remaining_ms": 598000, "server_t": 1735000000000}`
- **Latency ping response:** `{"type": "pong", "t": 1735000000000}`
- **Error (includes `client_seq` when associated with an action):** `{"type": "error", "code": "not_allowed", "msg": "...", "client_seq": 3}`
- **Game end (`reason` is optional: `completed` | `strikes` | `timeout` | `abandoned` | `cleanup`):** `{"type": "end", "result": "WON", "reason": "completed", "summary": {"strikes": 0, "progress": {"solved": 2, "required": 2}, "reason": "completed"}}`

---

## Phase 7 Additions (4P Coordinator Mode)

### New Client -> Server Actions (4P Only; raise `unknown_action` in 3P)
- `{"type": "action", "action": "set_power", "payload": {"comms": 60}, "client_seq": 21}` (`coordinator` only; `comms` int in `[20, 80]` step `5`, throttled at `400ms` min interval)
- `{"type": "action", "action": "toggle_vent", "payload": {"vent": 2}, "client_seq": 22}` (`coordinator` only; `vent` in `{1, 2, 3}`)
- `{"type": "action", "action": "override", "payload": {}, "client_seq": 23}` (`coordinator` only; one use per game)
- `{"type": "action", "action": "enter_auth", "payload": {"code": "482"}, "client_seq": 24}` (`agent` only; 3-digit string required before `enter_otp`)

### New Error Codes & Error `feedback`
`error` frames include `"feedback"` when extra structured data applies:
- `insufficient_power`: `{"subsystem": "comms" | "vault"}` (never leaks threshold)
- `system_locked`: `{"lockout_remaining_ms": <int>}`
- `vent_cooldown`: `{"cooldown_remaining_ms": <int>, "vent": <1|2|3>}`
- `vent_limit`: `{"max_open_vents": 2}`
- `override_used`, `override_unsafe`, `auth_required`

### Projection Additions in `state` (4P Only)
- **Coordinator:** `environment`: `{power: {comms, vault}, heat: {value, rate_per_s, at_ms}, vents: [{id, open, cooldown_until_ms}], lockout_until_ms, override: {available}, auth_code, auth_locked, max_open_vents, server_t}` (`auth_code` is `null` while `vault < auth_reveal_vault`).
- **Hacker:** `systems`: `{comms_online, locked, lockout_until_ms}`.
- **Agent:** `systems`: `{vault_online, auth_ok, locked, lockout_until_ms}`, `private.auth_status`.
- **Analyst:** `systems`: `{locked, lockout_until_ms}`, `ops_manual`: `{thresholds: {hacker_terminal_comms, otp_vault, auth_reveal_vault}, rules: [...]}`.

### Environment / Coordinator Events
Role-safe, number-free `event` summaries (`power_set`, `vent_toggled`, `override_used`, `env_overheat`, `env_lockout_end`) broadcast to `game_<id>`; full `at_ms` & payloads logged in `GameEventLog` and streamed to `game_<id>_judge` with tag `"env"`.

---

## Spectator / Judge WebSocket (`/ws/spectate/<room_code>/?token=<judge_token>`)

Strictly read-only stream (`SpectatorConsumer`). Does not alter session state, participant rows, player presence, or event logs.

### Close Codes
- `4401`: Invalid or missing `judge_token`.
- `4403`: Five read-only violations (attempting to send game actions or malformed frames).
- `4404`: Room not found.
- `4410`: Judge token rotated/revoked by the room host.
- `4429`: Spectator cap reached (`JUDGE_MAX_SPECTATORS`, default `20`) or IP temporarily throttled (`JUDGE_FAILED_ATTEMPTS_LIMIT`, default `10`).

### Client -> Server (Spectator)
- `{"type": "ping", "t": 1735000000000}` — Refreshes spectator TTL and triggers `pong`.
- `{"type": "sync"}` — Re-sends `lobby` (if `WAITING`) or full `judge_snapshot` + `clock` (+ `end` if finished).
- Any other message returns `{"type": "error", "code": "read_only", "msg": "Spectators cannot act"}` (capped at `JUDGE_MSG_RATE_PER_SEC` = 5/s, returning `"rate_limited"` above rate).

### Server -> Client (Spectator)
- `{"type": "lobby", "snapshot": { ... }}` (connected while room is `WAITING`)
- `{"type": "judge_snapshot", "version": 4, "session": {...}, "views": {"hacker": ..., "analyst": ..., "agent": ...}, "full": {...}, "answer_key": {...}, "players": [...], "events": [...], "timing": {"duration_ms": 600000}}`
- `{"type": "judge_state", "version": 5, "views": {...}, "full": {...}, "answer_key": {...}, "status": "ACTIVE"}`
- `{"type": "judge_event", "event": {"seq": 3, "role": "hacker", "action_type": "terminal_cmd", "payload": {"cmd": "diag"}, "result": {...}, "created_at": "...", "t_ms": 12500, "tag": "reveal"}}` (`tag`: `strike` | `solve` | `reveal` | `system` | `action`)
- `{"type": "presence", "players": [...]}`
- `{"type": "clock", "remaining_ms": 587500, "server_t": 1735000000000}`
- `{"type": "metrics", "server_t": 1735000002000, "ack_ms": {"p50": 0.0, "p95": 0.0, "max": 0.0, "n": 0}, "pipeline_ms": {...}, "broadcast_ms": {...}, "redis_ms": 0.4, "db_ms": 0.8, "actions_total": 3, "version": 5, "connections": {"players": 3, "spectators": 1}, "supervisor": "ok"}`
- `{"type": "end", "result": "WON", "reason": "completed", "version": 6}`
- `{"type": "revoked"}` (followed immediately by close `4410`)
- `{"type": "pong", "t": 1735000000000, "server_t": 1735000000005}`

---

## Phase 8 Additions (`GameEventLog` Payloads & Replay Hash Chain)

- Every `GameEventLog` row stores `at_ms` (relative integer milliseconds since `started_at`, or `null` only for pre-start legacy rows) alongside SHA-256 hash-chain columns `prev_hash` and `hash` computed via `sha256_hex(prev_hash + canonical_json({seq, role, action_type, payload, result, at_ms}))` (`"0" * 64` genesis for `seq == 1`).
- **`game_started` payload:** adds `"duration_ms": int` and `"expires_ms": int` (initial relative deadline).
- **`deadline_extended` / `deadline_shortened` payload:** includes `"delta_ms": int`, `"expires_ms": int`, and `"reason": str` (`"override"`, `"strike"`, etc.).
- **`game_ended` payload:** includes `{"result": str, "reason": str, "at_ms": int}`.
- Replay HTTP endpoints (`/replay/<code>/`, `/replay/<code>/data.json`, `/replay/<code>/frame/<i>.json`, `/replay/<code>/export.json`) are strictly read-only and post-game only (see [replay.md](file:///d:/HalfTruth/docs/replay.md)).

---

## Phase 9 Additions (Hardening, Backpressure & Framing)

- **Origin Gate:** All WebSocket endpoints (`/ws/lobby/`, `/ws/game/`, `/ws/spectate/`, `/ws/echo/`) require a valid non-null HTTP(S) `Origin` header matching `ALLOWED_HOSTS` / request `Host`; invalid or missing origins are rejected cleanly before `accept` with code `4403`.
- **Strict Frame Bounds:** Inbound client text frames must be valid UTF-8 JSON objects (`dict`) `<= 8192` bytes, container depth `<= 6`, `<= 32` keys per dict, and string length `<= 512` chars; violations emit `bad_message` or `bad_json` (and increment spectator `read_only` strike counter). Binary frames are rejected.
- **`client_seq` Validation:** When present on `action` messages, `client_seq` must be a positive integer (`>= 1`, non-boolean), otherwise rejected with `invalid_payload`.
- **Retryable & Backpressure Close / Error Codes:**
  - `1011`: Internal dependency failure during connect (e.g., Redis channel layer unavailable).
  - `1012`: Graceful server restart/shutdown (clients flush/reconnect automatically with exponential backoff + `sync`).
  - `4408`: Slow consumer backpressure disconnect (`> 100` queued outbound messages or `> 1 MB` queued bytes); precedes final frame `{"type": "error", "code": "slow_consumer", "msg": "..."}`. Clients treat `4408` as retryable.
  - `4429`: IP concurrent/new WS rate limit exceeded (`WS_MAX_CONCURRENT_PER_IP=20`, `WS_NEW_PER_MIN_PER_IP=10`) or Spectator cap/token throttle reached.
  - Database lock-timeout during `process_action`: returns `{"type": "error", "code": "internal", "msg": "Server busy — please try again.", "feedback": {"retry": true}}`.
