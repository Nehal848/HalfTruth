# Frontend Architecture (Phase 4)

The browser client uses Tailwind CSS (CDN), Alpine.js (CDN with `defer`), and native ES modules under `static/js/halftruth/` with zero build step.

## File Map

```text
static/js/halftruth/
├── boot.js                # Initializes $store.ht and active role component on alpine:init
├── socket.js              # GameSocket: WS reconnect/backoff, heartbeat, client_seq, stale guard
├── store.js               # Alpine store `ht`: reactive state, local timer interpolation, act()
├── ui.js                  # formatTime, formatRelativeTime, toast helpers, Web Audio SoundManager
└── roles/
    ├── hacker.js          # hackerTerminal Alpine component
    ├── analyst.js         # analystBlueprint Alpine component
    ├── agent.js           # agentDeck Alpine component
    └── coordinator.js     # coordinatorStub Alpine component (4P placeholder)

templates/game/
├── play.html              # Page shell; includes ONLY the active player's role partial
├── play_placeholder.html  # Phase 3 debug console at /play/<code>/debug/ (DEBUG=True only)
├── _hud.html              # Countdown ring, strikes, progress pips, connection pill, audio toggle
├── _presence.html         # Teammate list with connected indicators
├── _events.html           # Reverse-chronological role-safe event feed (max 50)
├── _end_screen.html       # WON / LOST overlay with stats and frozen controls
└── roles/
    ├── hacker.html        # Green-on-black monospace CLI + revealed serial/feed
    ├── analyst.html       # Blue blueprint grid + Wires/OTP/Notes tabs
    ├── _analyst_glossary.html
    ├── agent.html         # Amber industrial hardware deck (wires + OTP keypad)
    └── coordinator.html   # Cyan radar 4P placeholder stub
```

## Store Fields (`$store.ht`)

| Field / Getter | Type | Source |
|---|---|---|
| `connection` | `'connecting' \| 'open' \| 'reconnecting' \| 'closed'` | `GameSocket` lifecycle |
| `state` | `object` | Server-projected state (`state` frames, monotonic `version` guard) |
| `version` | `number` | Latest accepted state version |
| `remainingMs` / `durationMs` | `number` | Snaps to `clock` frames; interpolated locally via `performance.now()` |
| `players` | `array` | `presence` frames; emits disconnect/reconnect toasts |
| `events` | `array` | `event` frames (max 50, role-safe summaries) |
| `toasts` | `array` | Max 3 visible, `aria-live="polite"`, auto-dismissed |
| `inFlight` | `Set<number>` | Active `client_seq` numbers awaiting `ack` or `error` |
| `latencyMs` | `number \| null` | Smoothed RTT from 5s `ping`/`pong` |
| `result` | `null \| 'WON' \| 'LOST'` | Set by `end` frame, terminal `state.status`, or `time_expired` |
| `fatalError` | `string \| null` | Fatal WS close codes `4401`, `4403`, `4404` |
| `role`, `strikes`, `maxStrikes`, `progress`, `timeFraction`, `timeCritical`, `isFinished`, `controlsDisabled` | getters | Derived from `state`, `remainingMs`, `connection`, `result` |

## Message → UI Mapping

- `state` → updates `state` & `version` if `version >= currentVersion`; triggers strike shake/flash/sound if `strikes` increased.
- `clock` → snaps `remainingMs` to server authority.
- `presence` → updates `players` and raises `<nickname> disconnected` / `reconnected` toasts.
- `event` → prepends summary to `events` (capped at 50).
- `ack` → resolves `act()` promise and passes private `feedback` to the caller (e.g. Hacker terminal output).
- `error` → rejects `act()` and surfaces a friendly toast (or triggers `LOST` end screen on `time_expired`).
- `end` → displays `_end_screen.html`, locks controls, plays end cue once.

## Adding a New Role Panel

1. Create `templates/game/roles/<role>.html` with `data-role-panel="<role>"`.
2. Create `static/js/halftruth/roles/<role>.js` exporting `register<Role>Role(Alpine)` and pushing it onto `window.__htRoleRegisters`.
3. Add `<role>` to `ALLOWED_ROLES` in `apps/game/views.py`.
4. Use `$store.ht.act(action, payload, busyKey)` for mutations and `x-text` for all server-supplied strings.

## Accessibility & Security Checklist

- `x-text` used exclusively for server strings (never `x-html`).
- Patterns + text labels used alongside every colour indicator (wire patterns, LED text label, strike `X` markers).
- All controls are `<button>` / `<input>` / `<textarea>` with focus rings and keyboard support (`Tab`, `Enter`, `Escape`, arrow keys).
- `prefers-reduced-motion` disables shake, flash, and pulse animations.
- Audio cues are synthesized via Web Audio API, default to muted (`localStorage`), and unlock only after user interaction.
