# Generated WebSocket Message Types & Game Actions

> Auto-generated from `apps/*/consumers.py` and `apps/game/rules.py`. Do not hand-edit.

## Consumer Message `type` Identifiers

- `ack`
- `broadcast`
- `clock`
- `echo`
- `echo.broadcast`
- `end`
- `error`
- `game.presence`
- `judge_event`
- `judge_snapshot`
- `judge_state`
- `lobby`
- `lobby.closed`
- `lobby.kicked`
- `lobby.snapshot`
- `lobby.started`
- `pong`
- `presence`
- `presence.update`
- `revoked`
- `state`
- `voice_state`
- `voice_state_event`
- `webrtc_signal`

## Registered Game Actions

| Action | Allowed Roles | Scope |
|---|---|---|
| `answer_quiz` | `agent` | All modes |
| `cut_wire` | `agent` | All modes |
| `enter_auth` | `agent` | 4P only |
| `enter_otp` | `agent` | All modes |
| `rescue_connect` | `agent` | All modes |
| `rescue_hint` | `hacker, analyst, agent` | All modes |
| `rescue_inspect` | `hacker` | All modes |
| `rescue_start` | `hacker, analyst, agent, coordinator` | All modes |
| `rescue_submit` | `agent` | All modes |
| `rescue_support` | `coordinator` | 4P only |
| `round_interact` | `analyst, hacker, agent, coordinator` | All modes |
| `round_submit` | `agent` | All modes |
| `terminal_cmd` | `hacker` | All modes |
| `override` | `coordinator` | 4P only |
| `review_token` | `coordinator` | 4P only |
| `set_power` | `coordinator` | 4P only |
| `time_bank` | `coordinator` | 4P only |
| `toggle_vent` | `coordinator` | 4P only |
| `sync_bonus` | `agent, coordinator` | Education |
