# Spectator / Judge Mode (Phase 6)

The PARALLAX Judge Dashboard (`GET /spectate/<room_code>/?token=<judge_token>`) provides a strictly **read-only**, real-time broadcast console showing every role's isolated perspective, the puzzle answer key ("God View"), the full tagged event feed, and live measured server/network telemetry.

---

## 1. Obtaining and Rotating Judge Links

### Host Link in the Lobby
- Every `GameSession` generates a cryptographic `judge_token` at room creation.
- In the room lobby (`GET /room/<room_code>/`), the host can copy the link via **Copy Judge Link** (`GET /room/<room_code>/judge-link/`).
- Once opened in a browser:
  - The client stores the token in `sessionStorage` and calls `history.replaceState` to strip `?token=...` from the address bar so projector screenshots do not expose it.
  - The server stores the validated token in the browser's Django session so same-tab refreshes continue working without `?token=` in the URL.
  - Responses include `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, and `X-Robots-Tag: noindex`.
  - Log output passes through `apps.core.logging.TokenRedactingFilter`, replacing `?token=...` / `&token=...` with `token=[REDACTED]`.

### Revoking and Rotating a Compromised Link
- Only the room host can call **Regenerate judge link** in the lobby (`POST /room/<room_code>/judge-link/rotate/`, CSRF-protected).
- Rotation immediately updates `session.judge_token` and broadcasts `judge.revoke` to `game_<id>_judge`:
  - Connected judge dashboards receive `{"type": "revoked"}` and close cleanly with WebSocket code `4410`, displaying an informative notice.
  - Any subsequent HTTP or WebSocket request using the old token returns `404` / closes `4401`.

### Brute-Force Protection & Spectator Cap
- Invalid room codes, missing tokens, and wrong tokens all return identical `404 Not found.` responses (no room-existence oracle).
- Failed attempts per IP (`halftruth:judge_fail:<ip>`) are throttled at `JUDGE_FAILED_ATTEMPTS_LIMIT` (`10` by default) within `JUDGE_FAILED_ATTEMPTS_WINDOW_SECONDS` (`300` seconds), returning HTTP `429` or WebSocket close `4429`.
- Concurrent spectators per room are tracked in Redis (`halftruth:spec:<session_id>`, 30s TTL refreshed on `ping`) and capped at `JUDGE_MAX_SPECTATORS` (`20` by default; extra connections close `4429`).

---

## 2. Staff Room Directory (`/judge/`)

Staff accounts can browse all `WAITING`, `ACTIVE`, and recent finished (`WON`/`LOST`) rooms at `GET /judge/`, with direct `Spectate` links for open/live rooms and `Replay` links for finished matches (`/replay/<room_code>/`). Non-staff requests receive `404`.

Create or update a staff judge account via Django's management CLI:

```bash
python manage.py create_judge_user --username judge --password "change-me-now"
```

---

## 3. Dashboard Interface & Shortcuts

### Live Panes
- **2×2 Live Grid (default):** Renders synchronized read-only panels mirroring what **1. Hacker**, **2. Analyst**, **3. Field Agent**, and (in 4P) **4. Coordinator** currently see—without any interactive controls or submission forms. Each pane briefly highlights when that role's view changes and displays connection status + last action summary.
- **Coordinator Pane (4P):** Renders live Comms/Vault power split bar, current reactor heat with rate readout and heat-over-time SVG sparkline, 3 vent status badges (`ON`/`OFF`), Auth status (`AUTH XXX` or `AUTH LOCKED`), Dead-Man Override status (`OVR READY`/`OVR USED`), and `LOCKOUT` indicator. In `3P`, displays `Not in this game`.
- **Focus Mode (`1`–`4` or Focus button):** Expands a single role's view across the main stage.
- **Presenter Mode (`p`):** Enlarges typography and hides the technical telemetry strip for audience projection.
- **Freeze / Resume (`f`):** Pauses DOM updates while buffering incoming WebSocket frames (`N pending`), then flushes them and sends `sync` upon resuming.

### Keyboard Shortcuts

| Key | Action |
|---|---|
| `1` / `2` / `3` / `4` | Focus Hacker / Analyst / Agent / Coordinator pane |
| `g` | Toggle God View sidebar |
| `p` | Toggle Presenter layout (2×2 ↔ Presenter) |
| `f` | Toggle Freeze / Resume live updates |

*Shortcuts ignore keypresses inside inputs, textareas, and selects.*

### God View & Information Map
- **Answer Key:** Displays the authoritative **Wires** solution (`Cut Wire #...`, fired rule index & rule text, serial), **OTP** solution (6/8-digit code, header, cipher, shift pattern, LED modifier), and in **4P** the **Auth & Thresholds** card (`auth_code`, `auth_status`, `hacker_terminal_comms`, `otp_vault`, `auth_reveal_vault`, live split/heat, and clean-win `power_plan`).
- **Information Map:** Visual matrix showing which role holds each puzzle piece (`Hardware Serial`, `OTP Header & Hex Feed`, `Wire Rulebook`, `Header & LED Tables`, `Physical Wires`, `Keypad LED`, plus in 4P `Power/Heat Ops Manual` and `Power Grid & 3-Digit Auth`).
- **Raw Full State & Secrets (collapsible):** Expandable JSON inspector highlighting `meta`, `puzzles.*.secrets`, and coordinator secrets alongside the complete `world_state`.

### Full Event Feed & Timeline Bar
- Streams every `GameEventLog` row with `t_ms` (`MM:SS` since `started_at`), `#seq`, role, tag badge (`env`, `strike`, `solve`, `reveal`, `system`, `action`), and concise summary.
- Filterable by role (`all`, `hacker`, `analyst`, `agent`, `coordinator`, `system`) and tag (`all`, `env`, `strike`, `solve`, `reveal`, `system`), paired with a proportional timeline bar showing `strike` / `env_overheat` (rose), `override_used` / `env` (cyan), `solve` (green), and `reveal` (sky) markers.

---

## 4. Measured Metrics Glossary

All telemetry is measured directly from live operations (Redis list window `METRICS_WINDOW_SIZE = 200`):

| Metric | Where Measured | Meaning |
|---|---|---|
| `ack_ms` (`p50`, `p95`, `max`, `n`) | `GameConsumer._handle_action` | Player action turnaround from WebSocket receipt through DB transaction + ack send |
| `pipeline_ms` (`p50`, `p95`, `max`, `n`) | `pipeline.process_action` | DB row lock (`select_for_update`), rule validation/apply, and event append inside `transaction.atomic()` |
| `broadcast_ms` (`p50`, `p95`, `max`, `n`) | `broadcast.broadcast_state` | Server time to project and dispatch player + judge frames over Redis channel groups |
| `redis_ms` | `metrics.collect_metrics_snapshot` | Live Redis `PING` round-trip latency |
| `db_ms` | `metrics.collect_metrics_snapshot` | Live PostgreSQL `SELECT 1` round-trip latency |
| `Browser → Server RTT` | `SpectatorSocket` (`ping` / `pong`) | Exponentially smoothed client WebSocket RTT (`Date.now() - ping.t`) |
| `Sup` | `halftruth:supervisor:heartbeat` | `ok` if supervisor heartbeat < 5s old, otherwise `stale` or `missing` |

A snapshot JSON endpoint is also exposed for judges with a valid query token:
`GET /spectate/<room_code>/metrics.json?token=<judge_token>`

---

## 5. Demo Day Checklist

1. Start services (`docker compose up`) and verify `Sup: ok` in the telemetry strip.
2. Create a judge account if using the directory: `python manage.py create_judge_user --username judge --password ...`.
3. Open `/judge/` on a private staff tab or copy the room's Judge Link from the host lobby.
4. Confirm URL auto-cleaned `?token=` via `replaceState` before screen-sharing.
5. Toggle `g` to hide **God View** if projecting onto a shared audience screen alongside players, or keep **Presenter (`p`)** active on an audience display and full view on the judge laptop.
6. If any player accidentally sees the link, click **Regenerate judge link** in the host lobby to immediately revoke active tokens (`4410`).
7. After a match ends (`WON` or `LOST`), click **Open replay** in the finished-match banner to inspect frame-by-frame forensic replay and post-game summary (token is carried via `sessionStorage` and Django session cookie cleanly).
