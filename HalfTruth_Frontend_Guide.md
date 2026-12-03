# HalfTruth: Complete Frontend Guide

> Everything needed to build the full HalfTruth frontend: pages, routes, files, design system, JavaScript modules, WebSocket handling, per-role screens, RBAC behaviour, accessibility, testing and build order.
>
> Stack: Django templates · Tailwind CSS (CDN) · Alpine.js · vanilla ES modules · native WebSocket. No bundler, no React, no npm build step required.

**How to read this document**

- Items marked **(Plan)** come from `HalfTruth_Implementation_Plan.md`.
- Items marked **(Proposed)** are decisions made here to fill gaps. Freeze them with the backend before Phase 2 ends.
- The frontend is **never a security boundary**. It renders what the server sends and hides what the user cannot use. The server enforces everything.

---

## Table of Contents

1. [Frontend Principles](#1-frontend-principles)
2. [Tech Stack and Tooling](#2-tech-stack-and-tooling)
3. [Pages and Routes](#3-pages-and-routes)
4. [Complete File Tree](#4-complete-file-tree)
5. [Identity, Login and RBAC (UI side)](#5-identity-login-and-rbac-ui-side)
6. [Design System](#6-design-system)
7. [Template Layer](#7-template-layer)
8. [JavaScript Core Modules](#8-javascript-core-modules)
9. [WebSocket Contracts (Client Side)](#9-websocket-contracts-client-side)
10. [HTTP API Contracts](#10-http-api-contracts)
11. [Page Specifications](#11-page-specifications)
12. [Role Screen Specifications](#12-role-screen-specifications)
13. [Spectator and Replay Specifications](#13-spectator-and-replay-specifications)
14. [Error, Edge-Case and Overlay Handling](#14-error-edge-case-and-overlay-handling)
15. [Timer Behaviour](#15-timer-behaviour)
16. [Sound and Visual Feedback](#16-sound-and-visual-feedback)
17. [Accessibility](#17-accessibility)
18. [Responsive Design](#18-responsive-design)
19. [Frontend Security](#19-frontend-security)
20. [Performance](#20-performance)
21. [Testing Strategy](#21-testing-strategy)
22. [Build Order and Checklists](#22-build-order-and-checklists)
23. [Open Decisions](#23-open-decisions)

---

## 1. Frontend Principles

1. **Server is the source of truth.** The client never decides role, outcome, time left, or whether an action succeeded. It sends intent and renders the reply.
2. **The client only ever holds its own projection.** Do not build UI that assumes access to another role's fields. If a field is not in the payload, it does not exist.
3. **Render from state, do not mutate state.** All UI derives from the Alpine store. Incoming `state` messages replace the stored state wholesale.
4. **Ignore stale data.** Every state message carries `version`. Discard anything lower than or equal to the current version (except the first snapshot).
5. **Every action is idempotent.** Each action carries an incrementing `client_seq`. A control is disabled while its action is in flight.
6. **Refresh must be safe.** On connect the server sends a full snapshot and a clock message. A refresh restores the exact view and time.
7. **Never use `x-html` or `innerHTML` with server or user data.** Use `x-text` and `textContent`. Nicknames and terminal output are untrusted.
8. **No secrets in the DOM.** Not in hidden elements, not in `data-` attributes, not in comments, not in console logs.
9. **Progressive, not fancy.** The game must be playable on a plain tablet browser before any polish is added.
10. **Colour is never the only signal.** Wires, strikes, LEDs and statuses also use pattern, icon or text.

---

## 2. Tech Stack and Tooling

| Concern | Choice | Notes |
|---|---|---|
| Templating | Django templates | Server renders the shell and the role partial |
| Styling | Tailwind CSS via CDN **(Plan)** | Build step optional later; custom CSS only where Tailwind cannot reach |
| Reactivity | Alpine.js 3 **(Plan)** | Stores, components, `x-data`, `x-show`, `x-text`, `x-on` |
| Modules | Native ES modules (`<script type="module">`) | No bundler. Keep files small. |
| Realtime | Native `WebSocket` | One wrapper class in `ws.js` |
| Icons | Inline SVG | No icon font. Keep a small sprite in `static/img/icons.svg` |
| Fonts | System font stack for UI, one monospace stack for terminal | Avoid external font requests where possible |
| Audio | `HTMLAudioElement` / Web Audio | Muted by default |
| Lint/format | Prettier + ESLint (optional) | Add to pre-commit if the team wants it |
| JS tests | Vitest or plain Node test runner for pure modules | Optional; manual + Playwright cover the rest |
| E2E | Playwright (multi-context) | Simulates 3-4 players plus a judge |

**Browser support target:** latest two versions of Chrome, Edge, Firefox, Safari (desktop and iOS), Chrome Android. No IE.

**Script loading order in `base.html`:**

1. Tailwind CDN config
2. Alpine plugins (if any) with `defer`
3. `store.js`, `csrf.js`, `auth.js`, `toast.js`, `sound.js`, `ws.js` as modules
4. Page script (`pages/*.js`)
5. Alpine itself last, with `defer`, so stores are registered on `alpine:init`

**CDN note:** if the venue network is unreliable (listed risk in the Plan), vendor Tailwind and Alpine into `static/vendor/` for the demo build. Keep CDN for development.

---

## 3. Pages and Routes

### 3.1 Page inventory

| # | Page | URL | Audience | Template |
|---|---|---|---|---|
| 1 | Landing | `/` | Everyone | `landing.html` |
| 2 | How to Play | `/how-to-play/` | Everyone | `how_to_play.html` |
| 3 | Lobby | `/room/<code>/` | Players, host | `lobby/room.html` |
| 4 | Room Blocked (full, in progress, reclaim) | `/room/<code>/` (server picks view) | Late joiners, returning players | `lobby/room_blocked.html` |
| 5 | Game | `/play/<code>/` | Players with a role | `game/play.html` + `game/roles/<role>.html` |
| 6 | Spectator dashboard | `/spectate/<code>/?token=...` | Judge, host, staff | `spectate/dashboard.html` |
| 7 | Replay | `/replay/<code>/` | Participants (after end), judge, host, staff | `spectate/replay.html` |
| 8 | Admin | `/admin/` | Staff | Django admin |
| 9 | Errors | n/a | Anyone | `errors/400,403,404,429,500.html` |

Game page variants: Hacker, Analyst, Agent, Coordinator (4P only). Total distinct player-facing screens: landing, how-to-play, lobby, blocked, 4 role screens, spectator, replay, errors.

### 3.2 Overlays and modals (not separate pages)

| Overlay | Trigger |
|---|---|
| End screen (WON / LOST) | `end` message |
| Reconnecting banner | Socket closed unexpectedly |
| Reclaim seat modal | Rejoining with a known `session_key` while the seat is held |
| Kicked modal | Close code 4009 or lobby `kicked` event |
| Host left modal | Lobby `host_changed` or room closed |
| Teammate disconnected notice | `presence` event |
| Rate limited toast | Error code `rate_limited` or close 4008 |
| Session expired modal | Close code 4001 after play started |
| Confirm dialogs | Cut wire, submit OTP, Dead-Man Override |
| Help drawer | In-game "?" button, shows a role cheat sheet |
| Settings popover | Sound toggle, reduced motion, high contrast |

### 3.3 Navigation graph

```
Landing ──create──► Lobby (host) ──start──► Game ──end──► End overlay ──► Replay
   │                  ▲                       ▲
   └──join by code────┘                       └── reclaim (disconnect/refresh)
Judge link ──► Spectator ──(after end)──► Replay
Staff ──► /admin/
Any bad state ──► Error page
```

Redirect rules (client-assist only, server enforces):

- `/play/<code>/` with status WAITING: server redirects to `/room/<code>/`.
- `/room/<code>/` with status ACTIVE and the user is a participant: server redirects to `/play/<code>/`.
- Landing with an existing room membership: show a "Return to your room" card.

---

## 4. Complete File Tree

```
templates/
├── base.html
├── landing.html
├── how_to_play.html
├── lobby/
│   ├── room.html
│   ├── room_blocked.html
│   └── host_panel.html
├── game/
│   ├── play.html
│   └── roles/
│       ├── hacker.html
│       ├── analyst.html
│       ├── agent.html
│       └── coordinator.html
├── spectate/
│   ├── dashboard.html
│   ├── replay.html
│   └── panes/
│       ├── hacker_pane.html
│       ├── analyst_pane.html
│       ├── agent_pane.html
│       └── coordinator_pane.html
├── components/
│   ├── hud.html
│   ├── timer.html
│   ├── strikes.html
│   ├── progress.html
│   ├── teammates.html
│   ├── event_feed.html
│   ├── toast.html
│   ├── reconnect_banner.html
│   ├── end_screen.html
│   ├── reclaim_modal.html
│   ├── kicked_modal.html
│   ├── confirm_dialog.html
│   ├── help_drawer.html
│   ├── settings_popover.html
│   ├── role_guard.html
│   ├── player_status.html
│   ├── latency_badge.html
│   └── sound_toggle.html
└── errors/
    ├── 400.html
    ├── 403.html
    ├── 404.html
    ├── 429.html
    ├── 500.html
    └── ws_closed.html

static/
├── css/
│   ├── app.css              # tokens, animations, CRT effect, strike flash
│   ├── roles.css            # per-role palettes and role-specific components
│   └── print.css            # optional, for the how-to-play cheat sheets
├── js/
│   ├── core/
│   │   ├── ws.js            # WebSocket client wrapper
│   │   ├── store.js         # Alpine store(s)
│   │   ├── auth.js          # who am I (from /me/), never trusted for security
│   │   ├── guard.js         # UX-only redirects
│   │   ├── ws-codes.js      # close code -> UI behaviour
│   │   ├── csrf.js          # fetch wrapper with CSRF header
│   │   ├── api.js           # typed wrappers for HTTP endpoints
│   │   ├── timer.js         # remaining_ms interpolation
│   │   ├── sound.js         # audio manager
│   │   ├── toast.js         # toast queue
│   │   ├── a11y.js          # focus trap, live-region announcer
│   │   └── util.js          # clamp, debounce, formatMs, safeJson
│   ├── pages/
│   │   ├── landing.js
│   │   ├── how_to_play.js
│   │   ├── lobby.js
│   │   ├── host_panel.js
│   │   ├── play.js
│   │   ├── spectate.js
│   │   └── replay.js
│   └── roles/
│       ├── hacker.js
│       ├── analyst.js
│       ├── agent.js
│       └── coordinator.js
├── audio/
│   ├── cut.mp3
│   ├── strike.mp3
│   ├── success.mp3
│   ├── alarm.mp3
│   ├── tick.mp3
│   └── click.mp3
├── img/
│   ├── icons.svg
│   ├── wire-patterns.svg    # stripe/dot/zigzag patterns for colour-blind safety
│   ├── hardware-deck.svg
│   └── logo.svg
└── vendor/                  # optional local copies of Tailwind + Alpine for offline demo
```

### 4.1 One-line purpose per file

**Templates**

| File | Purpose |
|---|---|
| `base.html` | Root layout: head, CSP-friendly script tags, CSRF meta, toast container, reconnect banner slot, blocks |
| `landing.html` | Nickname, create room (3P/4P, difficulty), join by code, "return to room" card |
| `how_to_play.html` | Roles, rules, strikes, timer, short interactive walkthrough |
| `lobby/room.html` | Role slots, ready toggles, teammate list, copy room code, host panel include |
| `lobby/room_blocked.html` | "Room full", "Game in progress", reclaim options, watch-as-judge hint |
| `lobby/host_panel.html` | Start, kick, mode, difficulty, judge link, regenerate link |
| `game/play.html` | Game shell: HUD, role partial slot, overlays, sockets bootstrap |
| `game/roles/*.html` | One partial per role with its own interface |
| `spectate/dashboard.html` | 2x2 role panes, God View, event feed, metrics strip |
| `spectate/panes/*.html` | Read-only renderings of each role view for the judge |
| `spectate/replay.html` | Timeline scrubber, controls, role-view switcher, summary |
| `components/*.html` | Reusable includes, listed in section 7.3 |
| `errors/*.html` | Friendly error pages |

**JavaScript**

| File | Purpose |
|---|---|
| `core/ws.js` | Connection lifecycle, backoff, ping/pong, send helpers, message dispatch |
| `core/store.js` | Registers Alpine stores: `game`, `session`, `ui` |
| `core/auth.js` | Fetches `/api/rooms/<code>/me/`, exposes `nickname`, `role`, `is_host`, `status` |
| `core/guard.js` | Early redirects when the user clearly cannot be on this page |
| `core/ws-codes.js` | Maps close codes to behaviour (retry, modal, redirect) |
| `core/csrf.js` | Reads the CSRF token, attaches it to every unsafe request |
| `core/api.js` | `createRoom`, `joinRoom`, `claimRole`, `setReady`, `startGame`, `kick`, `regenJudgeLink`, `getMe`, `getReplay` |
| `core/timer.js` | Anchors `remaining_ms` to `performance.now()` and updates the displayed time |
| `core/sound.js` | Preload, play, mute persistence |
| `core/toast.js` | Queue, dedupe, auto-dismiss, aria-live |
| `core/a11y.js` | Focus trap for modals, announcer for screen readers |
| `core/util.js` | Small helpers |
| `pages/*.js` | One Alpine component or init script per page |
| `roles/*.js` | One Alpine component per role view |

---

## 5. Identity, Login and RBAC (UI side)

### 5.1 Identity model **(Plan + Proposed)**

| Identity | How it is established | Frontend responsibility |
|---|---|---|
| Guest | Django session cookie + nickname (**Plan**: `session_key` identifies participants) | Collect nickname, never ask for a password |
| Host | The guest who created the room (`host_session_key`) | Show host panel |
| Player | Guest who claimed a role | Show that role's view only |
| Judge | Holder of `judge_token` (**Plan**) | Show read-only dashboard |
| Staff | Django admin login (**Proposed**) | Link to `/admin/`, nothing else in the game UI |

There is no signup, no password and no OAuth in the MVP. This matches the "zero install" goal.

### 5.2 What the UI shows per identity

| UI element | Anon | Guest (in room) | Host | Player | Judge | Staff |
|---|---|---|---|---|---|---|
| Create / join forms | Yes | Yes | Yes | Yes | Yes | Yes |
| Lobby | No | Yes | Yes | Yes | No | Yes |
| Claim role, ready | No | Yes | Yes | Yes | No | No |
| Host panel (start, kick, mode, judge link) | No | No | Yes | No | No | Yes |
| Game view (own role only) | No | No | If holds role | Yes | No | No |
| Spectator dashboard | No | No | Yes (own room) | No | Yes (token) | Yes |
| Replay | No | No | Yes | After end | Yes (token) | Yes |
| Judge link text | No | No | Yes | **Never** | n/a | Yes |

### 5.3 How the frontend learns who the user is

`GET /api/rooms/<code>/me/` **(Proposed)** returns:

```json
{
  "nickname": "Asha",
  "role": "analyst",
  "is_host": false,
  "status": "ACTIVE",
  "mode": "3P",
  "can_spectate": false,
  "can_replay": false
}
```

`auth.js` stores this in `$store.session`. Components use it only to decide what to render. A forged value in DevTools must not grant anything, because every request and socket message is re-checked by the server.

### 5.4 Client-side guard (`guard.js`)

UX-only redirects:

| Situation | Behaviour |
|---|---|
| Opening `/play/<code>/` with no role | Redirect to `/room/<code>/` |
| Opening `/spectate/` without `token` in URL and not host/staff | Render the 403 page |
| Role mismatch (URL asks for a role view the user does not hold) | Show `role_guard.html` with a link back to own view |
| Room status WON/LOST | Offer replay link |

The server must return the same outcomes independently. The client guard only avoids a flash of the wrong screen.

### 5.5 Staff

Staff sign in through Django admin (`/admin/`). The game UI needs only a small "Admin" link, visible when `/me/` or a template flag says `user.is_staff`. Staff can open any spectate or replay page without a token.

---

## 6. Design System

### 6.1 Principles

- Dark, tactical, high-contrast "operations" look. Each role has its own accent so players can orient at a glance.
- Large touch targets. Minimum 44x44 px for any control.
- Motion is reduced when `prefers-reduced-motion` is set.

### 6.2 Colour tokens (CSS variables in `app.css`)

```css
:root {
  --bg: #0b0f14;
  --surface: #121821;
  --surface-2: #1a2230;
  --border: #263042;
  --text: #e6edf3;
  --text-dim: #8b98a9;
  --ok: #3fb950;
  --warn: #d29922;
  --danger: #f85149;
  --focus: #58a6ff;

  /* role accents (Proposed) */
  --hacker: #39ff88;      /* terminal green */
  --analyst: #4aa3ff;     /* blueprint blue */
  --agent: #ffb347;       /* hazard amber */
  --coordinator: #c792ea; /* radar violet */
  --judge: #e6edf3;       /* neutral white */
}
```

Check contrast: body text against `--bg` and each accent against `--surface` must meet WCAG AA (4.5:1 for text, 3:1 for large text and UI components).

### 6.3 Typography

| Use | Stack | Size |
|---|---|---|
| UI | `system-ui, -apple-system, "Segoe UI", Roboto, sans-serif` | 16px base |
| Terminal / hex / serial | `ui-monospace, "SF Mono", Menlo, Consolas, monospace` | 14-16px |
| HUD timer | Monospace, tabular numbers (`font-variant-numeric: tabular-nums`) | 32-48px |

### 6.4 Spacing, radius, elevation

- 4px spacing scale (Tailwind default).
- Radius: 8px cards, 12px modals, 999px chips.
- Elevation through border + subtle shadow, not heavy blur (keeps low-end devices smooth).

### 6.5 Component library (Tailwind + small custom classes)

| Component | Variants / states |
|---|---|
| Button | primary, secondary, danger, ghost; default, hover, focus-visible, disabled, loading (in-flight) |
| Input | text, code (6 chars, uppercase, monospace), numeric keypad |
| Chip | role chip, status chip (connected / disconnected / ready) |
| Card | role slot card (empty, taken, yours, ready) |
| Modal | focus-trapped, Esc closes unless blocking |
| Toast | info, success, warning, error |
| Gauge | thermal gauge (Coordinator) |
| Slider | power slider (Coordinator) |
| Hold button | hold-to-confirm with progress ring |
| Terminal | scrollback list + prompt input |
| Table | rulebook rows, key-derivation matrix |
| Badge | latency (green < 100ms, amber < 250ms, red above) |

### 6.6 Wire visual language (colour-blind safe)

Each wire has a colour **and** a pattern **and** a label:

| Colour | Pattern | Label |
|---|---|---|
| Red | solid | R |
| Blue | diagonal stripes | B |
| Yellow | dots | Y |
| Green | zigzag | G |
| White | double line | W |
| Black | crosshatch | K |

Cut wires render as two separated stubs with a spark animation and a "CUT" label.

### 6.7 Animations (all disabled under reduced motion)

| Name | Where | Duration |
|---|---|---|
| `strike-flash` | Full-screen red flash on strike | 400ms |
| `shake` | Offending control on error | 250ms |
| `pulse-warn` | Timer under 30s | 1s loop |
| `crt-flicker` | Hacker terminal | subtle, optional |
| `spark` | Wire cut | 300ms |
| `slide-in` | Toast, drawer | 200ms |

---

## 7. Template Layer

### 7.1 `base.html`

Responsibilities:

- `<meta name="csrf-token" content="{{ csrf_token }}">`
- `<meta name="viewport" content="width=device-width, initial-scale=1">`
- `<meta name="referrer" content="no-referrer">` (also set the HTTP header server-side; protects the judge token)
- Tailwind CDN script and config (extend theme with role colours)
- Link `app.css`, `roles.css`
- Blocks: `title`, `head_extra`, `body_class`, `content`, `scripts`
- Includes: `components/toast.html`, `components/reconnect_banner.html`
- A visually hidden `aria-live="polite"` region for announcements
- A skip link: "Skip to main content"
- Registers Alpine stores before Alpine starts

Skeleton:

```html
{% load static %}
<!doctype html>
<html lang="en" class="h-full">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="csrf-token" content="{{ csrf_token }}">
  <meta name="referrer" content="no-referrer">
  <title>{% block title %}HalfTruth{% endblock %}</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <link rel="stylesheet" href="{% static 'css/app.css' %}">
  <link rel="stylesheet" href="{% static 'css/roles.css' %}">
  {% block head_extra %}{% endblock %}
</head>
<body class="bg-[var(--bg)] text-[var(--text)] h-full {% block body_class %}{% endblock %}">
  <a href="#main" class="sr-only focus:not-sr-only">Skip to main content</a>
  {% include "components/reconnect_banner.html" %}
  <main id="main">{% block content %}{% endblock %}</main>
  {% include "components/toast.html" %}
  <div id="sr-announcer" class="sr-only" aria-live="polite"></div>

  <script type="module" src="{% static 'js/core/store.js' %}"></script>
  {% block scripts %}{% endblock %}
  <script defer src="https://cdn.jsdelivr.net/npm/alpinejs@3.x.x/dist/cdn.min.js"></script>
</body>
</html>
```

(Pin exact Alpine/Tailwind versions in the real file.)

### 7.2 Context variables passed by Django

| Variable | Pages | Meaning |
|---|---|---|
| `room_code` | lobby, play, spectate, replay | 6-char code |
| `ws_path` | lobby, play, spectate | e.g. `/ws/game/ABC123/` |
| `role` | play | Server-decided role |
| `role_partial` | play | Template path for the role view |
| `is_host` | lobby, play | Boolean |
| `mode` | lobby, play | `3P` or `4P` |
| `status` | all room pages | WAITING / ACTIVE / WON / LOST |
| `judge_link` | lobby (host only) | Full URL with token; **never** rendered for non-hosts |
| `is_staff` | all | Shows the admin link |

Never put solution data, serials or secrets in template context. Initial game data arrives only over the WebSocket.

### 7.3 Component includes

| Component | Used by | Notes |
|---|---|---|
| `hud.html` | play, spectate panes | Composes timer, strikes, progress, teammates, event feed |
| `timer.html` | hud | Shows `mm:ss`, warning and critical styles |
| `strikes.html` | hud | N of `max_strikes` icons, with text "Strikes 1/3" |
| `progress.html` | hud | `solved / required` modules |
| `teammates.html` | hud, lobby | Role chip + connected state |
| `event_feed.html` | hud, spectate | Last N events, newest on top |
| `toast.html` | base | Stack in a fixed corner |
| `reconnect_banner.html` | base | Top banner, hidden when connected |
| `end_screen.html` | play | Full-screen overlay |
| `reclaim_modal.html` | lobby, play | "Rejoin as <role>?" |
| `kicked_modal.html` | lobby, play | Blocking, one button back to landing |
| `confirm_dialog.html` | agent, coordinator | Generic confirm with focus trap |
| `help_drawer.html` | play | Role cheat sheet |
| `settings_popover.html` | play | Sound, motion, contrast |
| `role_guard.html` | play | Wrong-role notice |
| `player_status.html` | lobby, hud | Dot + text, not colour only |
| `latency_badge.html` | hud, spectate | Round-trip ms |
| `sound_toggle.html` | hud, settings | Persists in `localStorage` |

---

## 8. JavaScript Core Modules

All modules are ES modules. Shared state lives in Alpine stores. Keep modules free of DOM access where possible (testable in Node).

### 8.1 `util.js`

```js
export const clamp = (n, lo, hi) => Math.min(hi, Math.max(lo, n));
export const formatMs = (ms) => {
  const s = Math.max(0, Math.ceil(ms / 1000));
  const m = Math.floor(s / 60);
  return `${String(m).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
};
export const safeJson = (text) => { try { return JSON.parse(text); } catch { return null; } };
export const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
```

### 8.2 `csrf.js`

- Reads the token from `<meta name="csrf-token">`.
- Exports `csrfFetch(url, options)` that adds `X-CSRFToken`, `Content-Type: application/json`, `credentials: "same-origin"`, and parses JSON.
- On 403 with a CSRF reason, refreshes the page once, then shows an error.

### 8.3 `api.js`

Typed wrappers around `csrfFetch`. Each returns `{ ok, status, data }` and never throws on HTTP errors, only on network failure.

| Function | Request | Used by |
|---|---|---|
| `createRoom({nickname, mode, difficulty})` | `POST /api/rooms/` | landing |
| `joinRoom(code, nickname)` | `POST /api/rooms/<code>/join/` | landing |
| `getMe(code)` | `GET /api/rooms/<code>/me/` | auth.js |
| `claimRole(code, role)` | `POST /api/rooms/<code>/claim/` | lobby |
| `releaseRole(code)` | `POST /api/rooms/<code>/release/` | lobby |
| `setReady(code, ready)` | `POST /api/rooms/<code>/ready/` | lobby |
| `startGame(code)` | `POST /api/rooms/<code>/start/` | host panel |
| `kick(code, participantId)` | `POST /api/rooms/<code>/kick/` | host panel |
| `setMode(code, mode)` | `POST /api/rooms/<code>/mode/` | host panel |
| `regenJudgeLink(code)` | `POST /api/rooms/<code>/judge-link/regenerate/` | host panel |
| `getReplay(code)` | `GET /api/rooms/<code>/replay/` | replay |

### 8.4 `auth.js`

```js
import { getMe } from "./api.js";

export async function loadSession(code) {
  const res = await getMe(code);
  if (!res.ok) return null;
  Alpine.store("session").set(res.data);   // nickname, role, is_host, status, mode
  return res.data;
}
```

Rules: never persist role or host flag in `localStorage` for security decisions. Nickname may be cached in `localStorage` to prefill the landing form.

### 8.5 `store.js` (Alpine stores)

```js
document.addEventListener("alpine:init", () => {
  Alpine.store("session", {
    nickname: "", role: null, is_host: false, status: null, mode: "3P",
    set(data) { Object.assign(this, data); },
  });

  Alpine.store("game", {
    state: null,            // role projection from server
    version: -1,
    remainingMs: 0,         // last server value
    displayMs: 0,           // interpolated for display
    events: [],             // last 50 events
    connected: false,
    reconnecting: false,
    latencyMs: null,
    presence: {},           // role -> {connected, nickname}
    inFlight: new Set(),    // action keys in progress
    ended: null,            // { result, summary } once ended
    error: null,

    applyState(msg) {
      if (msg.version <= this.version && this.state) return false;  // stale
      this.version = msg.version;
      this.state = msg.state;
      return true;
    },
    pushEvent(ev) { this.events.unshift(ev); this.events.length = Math.min(this.events.length, 50); },
  });

  Alpine.store("ui", {
    soundOn: false,
    reducedMotion: matchMedia("(prefers-reduced-motion: reduce)").matches,
    highContrast: false,
    helpOpen: false,
    settingsOpen: false,
    toasts: [],
  });
});
```

### 8.6 `ws.js`: WebSocket client wrapper

Responsibilities:

1. Build the URL from `location.protocol` (`wss:` on HTTPS) and the server-provided `ws_path`.
2. Connect, track state, expose `send(obj)`.
3. Reconnect with exponential backoff and jitter **(Plan)**.
4. Send `ping` every 5 seconds and compute round-trip latency **(Plan)**.
5. Route inbound messages by `type` to registered handlers.
6. Respect close codes (see 9.4): some retry, some do not.
7. Show the reconnect banner while down; the server sends a snapshot on reconnect **(Plan)**.

```js
export class GameSocket {
  constructor(path, handlers = {}) {
    this.path = path;
    this.handlers = handlers;       // { state, event, clock, error, pong, end, presence, ... }
    this.attempt = 0;
    this.seq = 0;
    this.closedByClient = false;
    this.pingTimer = null;
  }

  url() {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${location.host}${this.path}`;
  }

  connect() {
    this.ws = new WebSocket(this.url());
    this.ws.onopen = () => {
      this.attempt = 0;
      this.handlers.open?.();
      this.pingTimer = setInterval(() => this.ping(), 5000);
    };
    this.ws.onmessage = (e) => {
      const msg = safeJson(e.data);
      if (!msg || !msg.type) return;
      if (msg.type === "pong") this.handlePong(msg);
      this.handlers[msg.type]?.(msg);
    };
    this.ws.onclose = (e) => {
      clearInterval(this.pingTimer);
      this.handlers.close?.(e);
      const policy = closePolicy(e.code);          // from ws-codes.js
      if (!this.closedByClient && policy.retry) this.scheduleReconnect();
    };
    this.ws.onerror = () => {};                    // onclose follows
  }

  scheduleReconnect() {
    const base = Math.min(30000, 500 * 2 ** this.attempt++);
    const jitter = Math.random() * base * 0.3;
    setTimeout(() => this.connect(), base + jitter);
  }

  nextSeq() { return ++this.seq; }

  send(obj) {
    if (this.ws?.readyState !== WebSocket.OPEN) return false;
    this.ws.send(JSON.stringify(obj));
    return true;
  }

  action(name, payload = {}) {
    const client_seq = this.nextSeq();
    const ok = this.send({ type: "action", action: name, payload, client_seq });
    return ok ? client_seq : null;
  }

  ping() { this.send({ type: "ping", t: Date.now() }); }
  handlePong(msg) { this.latency = Date.now() - msg.t; this.handlers.latency?.(this.latency); }
  close() { this.closedByClient = true; this.ws?.close(); }
}
```

Notes:

- `client_seq` should survive a reconnect within the same page load (do not reset on reconnect). After a full page refresh it restarts; the server must tolerate that (design point to confirm with backend: scope idempotency to `(participant, client_seq)` plus a recent window, or let the client seed `client_seq` from `Date.now()`).
- Never send messages before `open`. Queue nothing: dropping an action on a closed socket is correct, show a toast "Not connected".
- Message size limit and rate limit exist server-side **(Plan)**; the client also throttles sends (max about 10 per second) to avoid self-inflicted `rate_limited` errors.

### 8.7 `ws-codes.js` **(Proposed)**

| Code | Meaning | Retry | UI |
|---|---|---|---|
| 1000 | Normal close (game ended or client left) | No | Nothing |
| 1001 / 1006 | Going away / abnormal drop | Yes | Reconnect banner |
| 1011 | Server error | Yes (limited) | Banner, then error page after N tries |
| 4001 | Not authenticated | No | Session-expired modal, link to landing |
| 4003 | Forbidden role/token | No | `403` screen or `role_guard` |
| 4004 | Room not found / expired | No | `404` screen |
| 4008 | Rate limited | Yes (after delay) | Toast, wait 3s |
| 4009 | Kicked by host | No | Kicked modal |
| 4010 | Game ended, no live socket needed | No | End screen / replay link |

```js
export function closePolicy(code) {
  switch (code) {
    case 1000: case 4001: case 4003: case 4004: case 4009: case 4010:
      return { retry: false };
    default:
      return { retry: true };
  }
}
```

### 8.8 `timer.js`

See section 15 for the full logic. Exposes `startTimer(store)` and `syncClock(remainingMs)`.

### 8.9 `toast.js`

- `toast(message, {type = "info", ttl = 4000})`.
- Deduplicate identical messages within 1 second.
- Max 4 visible; older ones are removed.
- Container has `role="status"` and `aria-live="polite"`; errors use `role="alert"`.

### 8.10 `sound.js`

- Preload files on first user gesture (browsers block autoplay).
- Muted by default **(Plan)**. Preference stored in `localStorage` under `halftruth.sound`.
- API: `play("strike" | "cut" | "success" | "alarm" | "tick" | "click")`.
- Never play sound when `soundOn` is false or the tab is hidden.

### 8.11 `a11y.js`

- `trapFocus(el)` / `releaseFocus()` for modals.
- `announce(text)` writes to the `#sr-announcer` live region (for strikes, solves, timer milestones at 60s, 30s, 10s).

### 8.12 `guard.js`

See 5.4.

---

## 9. WebSocket Contracts (Client Side)

### 9.1 Endpoints

| Socket | Path | Who | Direction |
|---|---|---|---|
| Lobby | `ws/lobby/<code>/` **(Plan)** | Players, host | Both |
| Game | `ws/game/<code>/` **(Plan)** | Players with a role | Both |
| Spectate | `ws/spectate/<code>/?token=<judge_token>` **(Plan)** | Judge, host, staff | Server to client only |

### 9.2 Client to server messages

```json
{"type": "action", "action": "cut_wire", "payload": {"wire_id": 3}, "client_seq": 12}
{"type": "ping", "t": 1735000000000}
```

**Action catalogue (Proposed, freeze with backend):**

| Role | `action` | `payload` |
|---|---|---|
| Agent | `cut_wire` | `{wire_id}` |
| Agent | `toggle_switch` | `{switch_id}` |
| Agent | `keypad_submit` | `{code}` |
| Hacker | `terminal_command` | `{command, args?}` (commands: `ping`, `diag`, `scan`, `help`, `clear` is client-only) |
| Analyst | `note` (optional, client-local by default) | none: notes are stored in the browser only |
| Coordinator | `set_power` | `{comms, vault}` (sum 100) |
| Coordinator | `toggle_vent` | `{vent_id}` |
| Coordinator | `override` | `{}` |

The role is **never** in the message. The server derives it **(Plan)**.

### 9.3 Server to client messages **(Plan)**

```json
{"type": "state", "version": 41, "state": { "...role view..." }}
{"type": "event", "kind": "wire_cut", "by": "agent", "feedback": {"correct": false}}
{"type": "clock", "remaining_ms": 183000}
{"type": "error", "code": "not_allowed", "msg": "Role cannot perform this action"}
{"type": "pong", "t": 1735000000000}
{"type": "end", "result": "WON", "summary": {}}
```

**Additional messages (Proposed):**

```json
{"type": "presence", "role": "analyst", "nickname": "Asha", "connected": false}
{"type": "ack", "client_seq": 12}
{"type": "lobby_state", "slots": [...], "host": "...", "status": "WAITING"}
{"type": "kicked"}
{"type": "game_started", "play_url": "/play/ABC123/"}
{"type": "host_changed", "nickname": "Ravi"}
```

### 9.4 Message handling table

| Message | Store effect | UI effect |
|---|---|---|
| `state` | `applyState`; ignore if stale | Re-render role view |
| `clock` | `syncClock(remaining_ms)` | Timer snaps to server value |
| `event` | `pushEvent` | Feed entry, sound, flash on strike, toast for team-wide events |
| `error` | `error = {code, msg}` | Toast, clear in-flight flag, shake the control |
| `pong` | `latencyMs` | Latency badge |
| `end` | `ended = {result, summary}` | End overlay, disable controls, stop timer, stop ticking sound |
| `presence` | `presence[role]` | Teammate chip, "disconnected" toast |
| `ack` | Remove `client_seq` from in-flight | Re-enable control |
| `kicked` | n/a | Kicked modal |
| `game_started` | n/a | `location.href = play_url` |

### 9.5 Error codes the UI must handle **(Proposed list, extends Plan)**

| Code | Meaning | UI |
|---|---|---|
| `not_allowed` | Role cannot do this | Toast |
| `game_not_active` | Game not running | Toast, refresh state |
| `time_expired` | Past `expires_at` | End overlay (wait for `end`) |
| `rate_limited` | Too many actions | Toast, brief disable |
| `invalid_payload` | Validation failed | Toast |
| `duplicate` | Same `client_seq` seen | Ignore silently |
| `locked_out` | Coordinator lockout after overheat | Show lockout countdown |
| `insufficient_power` | 4P power requirement not met | Toast with the needed subsystem |
| `attempts_exhausted` | OTP attempts used up | Disable keypad |

### 9.6 Sequence: sending an action

1. User clicks a control.
2. Component checks `!store.inFlight.has(key)`; adds key; disables the control.
3. `socket.action(name, payload)` returns `client_seq`.
4. Server processes under a row lock, then broadcasts projected `state` and `event`.
5. On `ack`, `state` (version increased) or `error`: remove from `inFlight`, re-enable.
6. Safety net: if nothing arrives within 5 seconds, clear the flag and show "No response, try again".

### 9.7 Sequence: reconnect

1. Socket drops. Banner appears. Controls are disabled.
2. Backoff reconnect.
3. On open, the server sends a full `state` snapshot and a `clock`.
4. Client accepts the snapshot even if `version` equals the old one (reset the stale check on every new connection: set `version = -1` in the `open` handler).
5. Banner clears, controls re-enable, and in-flight actions are cleared.

---

## 10. HTTP API Contracts

**(Proposed, except where marked Plan.)** All endpoints are JSON, CSRF-protected, session-cookie authenticated.

| Method | Path | Body | Success | Errors |
|---|---|---|---|---|
| POST | `/api/rooms/` | `{nickname, mode, difficulty}` | `201 {code, redirect}` | 400 validation |
| POST | `/api/rooms/<code>/join/` | `{nickname}` | `200 {redirect}` | 404 no room, 409 room full / in progress (include `reclaim_available`) |
| GET | `/api/rooms/<code>/me/` | none | `200 {nickname, role, is_host, status, mode, can_spectate, can_replay}` | 404, 403 |
| POST | `/api/rooms/<code>/claim/` | `{role}` | `200 {role}` | 409 `role_taken`, 400 invalid role for mode |
| POST | `/api/rooms/<code>/release/` | none | `200` | 409 if game started |
| POST | `/api/rooms/<code>/ready/` | `{ready}` | `200` | 409 if no role |
| POST | `/api/rooms/<code>/start/` | none | `200 {play_url}` | 403 not host, 409 not all roles ready |
| POST | `/api/rooms/<code>/kick/` | `{participant_id}` | `200` | 403 not host |
| POST | `/api/rooms/<code>/mode/` | `{mode}` | `200` | 403, 409 if roles conflict |
| POST | `/api/rooms/<code>/judge-link/regenerate/` | none | `200 {judge_link}` | 403 not host |
| GET | `/api/rooms/<code>/replay/` | none | `200 {meta, frames[], summary}` | 403, 409 if game still active |
| GET | `/health` **(Plan)** | none | `200` | n/a |

Standard error body:

```json
{"error": {"code": "role_taken", "message": "That role was just claimed."}}
```

UI maps `error.code` to a human message. Never show raw server messages without escaping.

---

## 11. Page Specifications

### 11.1 Landing (`/`)

**Purpose:** get a nickname and put the user into a room.

**Layout (top to bottom):**

1. Logo + tagline ("Nobody holds the whole truth.")
2. "Return to your room" card (only if the server reports an existing membership)
3. Nickname input (required, 2-20 chars, trimmed)
4. Two panels side by side (stacked on mobile):
   - **Create room:** mode radio (3 Players / 4 Players), difficulty select (Easy / Normal / Hard), "Create room" button
   - **Join room:** 6-character code input (uppercase, monospace, auto-formatted), "Join" button
5. Links: How to Play, GitHub/README
6. Footer: version

**Behaviour:**

- Code input: force uppercase, strip characters outside the room alphabet `ABCDEFGHJKMNPQRSTUVWXYZ23456789` **(Plan)**, enforce length 6, validate before enabling the button.
- Pressing Enter submits the focused panel.
- Nickname is prefilled from `localStorage` and saved on success.
- On success, redirect to `/room/<code>/`.
- Errors inline under the field (not only toast): invalid code, room not found, room full, name taken.
- Loading state on the button while the request runs; prevent double submit.

**Script:** `pages/landing.js`. Alpine component `landing()` with `nickname`, `mode`, `difficulty`, `code`, `busy`, `errors`.

### 11.2 How to Play (`/how-to-play/`)

- Short game premise (3 sentences).
- Role cards: Hacker, Analyst, Agent, Coordinator (4P), each with icon, accent colour, "You see / You do / Your teammates need".
- A worked example of one wire puzzle (serial, rule, cut) as a static illustration.
- Rules: timer, strikes, win/lose, "talk to each other out loud or in your own call, because there is no in-game voice **(Plan: WebRTC is roadmap only)**".
- Tips for communication ("read exactly what you see", "confirm before cutting").
- CTA: Back to landing.

Script: `pages/how_to_play.js` (tab switching between roles).

### 11.3 Lobby (`/room/<code>/`)

**Layout:**

- Header: room code (large, monospace) with **Copy code** and **Copy invite link** buttons; mode badge (3P/4P); status.
- **Role slots grid:** 3 or 4 cards. Each shows role name, icon, one-line description, state (Open, Taken by <nick>, You, Ready).
- **Players list:** nickname, role, ready, connected.
- **Your controls:** Claim / Release role (on a card), **Ready** toggle (enabled only when you hold a role).
- **Host panel** (host only): Start game, Kick, change mode (before anyone claims, or with conflict warning), difficulty, Judge link with Copy and Regenerate.
- Banner: "Waiting for N more players" or "All set. Host can start."

**Behaviour:**

1. On load: `loadSession(code)`, then connect `ws/lobby/<code>/`. Polling fallback every 3s if the socket fails **(Plan)**.
2. Claim: optimistic highlight, then reconcile with server `lobby_state`. On 409 `role_taken`, show a toast and refresh.
3. Two simultaneous claims: exactly one wins **(Plan acceptance)**; the loser sees the error and the card updates.
4. Ready toggle: sends `setReady`. Releasing a role un-readies.
5. Start button (host): enabled only when all roles for the mode are filled and ready. On `game_started`, everyone navigates to `/play/<code>/`.
6. Kicked: modal then redirect to landing.
7. Host leaves: server picks a new host (`host_changed`) or closes the room. Show a modal either way.

**Script:** `pages/lobby.js` and `pages/host_panel.js`.

### 11.4 Room Blocked (`lobby/room_blocked.html`)

Shown when someone opens `/room/<code>/` and cannot join normally.

| Case | Message | Actions |
|---|---|---|
| Room full | "This room is full." | Back to landing |
| Game in progress, user not a participant | "A game is in progress." | Back to landing; hint: "Judges use the judge link" |
| Game in progress, user is a participant | Auto-redirect to `/play/` | n/a |
| Seat held but session cookie lost | "Reclaim your seat?" | Reclaim (see 14.3) |
| Game ended | "This game has finished." | View replay if allowed |

### 11.5 Game shell (`/play/<code>/`)

**Layout:**

```
┌──────────────────────────────────────────────────────────┐
│ HUD: Timer | Strikes | Progress | Teammates | Latency | ⚙ ?│
├──────────────────────────────────────────────────────────┤
│                                                          │
│                  ROLE VIEW (one partial)                 │
│                                                          │
├──────────────────────────────────────────────────────────┤
│ Event feed (collapsible on mobile)                       │
└──────────────────────────────────────────────────────────┘
Overlays: reconnect banner, end screen, modals, toasts
```

**Boot sequence (`pages/play.js`):**

1. Read `ws_path`, `role`, `room_code` from template data attributes (not from the URL query).
2. `loadSession(code)` and run `guard.js`.
3. Create `GameSocket` with handlers from section 9.4.
4. Start timer loop.
5. Mount the role component (already in the DOM from the server-chosen partial).
6. On `end`, show the overlay, stop timers, close the socket gracefully.

**HUD content (`components/hud.html`):**

| Element | Detail |
|---|---|
| Timer | `mm:ss`, turns amber under 60s and red + pulsing under 30s |
| Strikes | `max_strikes` icons, filled ones count, plus text "1/3" |
| Progress | `solved / required` with a segmented bar |
| Teammates | Chips for each role: name, connected dot, plus text "offline" when down |
| Latency | Badge from ping/pong |
| Controls | Sound toggle, help (?), settings |
| Event feed | Last 5 shown, full list in a drawer; entries are role-appropriate (see 11.6) |

### 11.6 Event feed content

Events are what the server decides to send each role. Frontend rules:

- Render `kind` through a lookup table to human text. Unknown kinds fall back to a generic line.
- Wire-cut feedback shown to everyone must not leak solution detail beyond what the server includes in `feedback`.
- Each entry: timestamp (relative, "12s ago"), actor role chip, text, and an icon for success/strike/info.

### 11.7 End screen (`components/end_screen.html`)

- Overlay with focus trap.
- **WON:** success sound, green accent, "Mission complete", time remaining, strikes used.
- **LOST:** reason (timeout / strikes / overheat), red accent.
- Summary from `end.summary`: per-role action count, time per puzzle, strikes (fields as provided by the server).
- Buttons: **View replay** (if `can_replay`), **Back to lobby / home**.
- Controls underneath are disabled; the socket may be closed.

---

## 12. Role Screen Specifications

General rules for every role view:

- Component receives data from `$store.game.state` only.
- Missing fields render as skeletons/dashes, never as crashes.
- Every actionable control has: default, hover, focus-visible, in-flight (disabled + spinner), error (shake) and disabled-by-state variants.
- A short "Your job" strip at the top reminds the player what they do and what teammates need from them.

### 12.1 Projected state shapes (Proposed)

Base fields in every projection **(Plan, projector base)**: `version`, `strikes`, `max_strikes`, `progress`.

```json
// Hacker
{ "serial": "KX-4821", "feed": ["3F A1 9C ...", "..."], "hints": ["..."], "terminal_log": [] }

// Analyst
{ "rulebook": { "wires": [{"id": "r1", "when": "serial ends in odd digit", "then": "cut the second blue wire"}] },
  "matrix": [["A","B"],["..."]], "checksum": "sum of digits mod 7", "key_table": {} }

// Agent
{ "wires": [{"id": 1, "color": "red", "pattern": "solid", "cut": false}],
  "controls": { "leds": {"A": "on"}, "switches": {"s1": false}, "keypad": "" },
  "attempts_left": 3 }

// Coordinator (4P)
{ "power": {"comms": 50, "vault": 50}, "heat": 10, "vents": {"v1": true},
  "override": {"available": true, "active": false}, "lockout_ms": 0 }
```

The exact field names must match the final `projector.py`. Treat this block as a placeholder contract and update it when the backend freezes the schema **(Plan: freeze by end of Phase 2)**.

### 12.2 Hacker: CLI terminal

**Theme:** green on near-black, monospace, subtle scanlines.

**Layout:**

1. Header strip: "HACKER // terminal", serial number in a prominent box.
2. **Hex feed panel:** scrolling lines of encrypted data. Monospace, selectable (players read it aloud), a "copy line" button.
3. **Terminal:** scrollback list and a prompt `>`.
4. **Hints panel:** OTP hints.

**Interactions:**

| Action | Behaviour |
|---|---|
| Type a command + Enter | Local parse; valid commands send `terminal_command`; output arrives via `state.terminal_log` or `event` |
| Up/Down arrows | Command history (client-only, last 50) |
| Tab | Autocomplete command names |
| `help` | Client-side list of commands |
| `clear` | Clears local scrollback only |
| `ping`, `diag`, `scan` | Sent to server, results appear in the log |
| Click a hex line | Highlights it (local only, helps reading aloud) |

**Rules:**

- Terminal output is rendered with `x-text` / `textContent`.
- Auto-scroll to the bottom unless the user scrolled up; show "Jump to latest".
- Keep at most 500 lines in the DOM.
- In 4P, if `comms` power is too low, commands return `insufficient_power`; show the line in red text with a "[LOW POWER]" prefix.

**Component:** `roles/hacker.js` → `hackerTerminal()` with `input`, `history`, `historyIndex`, `lines`, `submit()`, `complete()`.

### 12.3 Analyst: blueprint page

**Theme:** blue-on-dark-blue grid paper, light borders.

**Layout:**

1. Header: "ANALYST // blueprint".
2. **Rulebook:** tables of conditional rules (collapsible sections: Wires, Cipher, Keypad).
3. **Decryption matrix / key table.**
4. **Checksum formulas.**
5. **Notes scratchpad:** free-text area, stored in `localStorage` per room (`halftruth.notes.<code>`). Never sent to the server.
6. **Search/filter box** for rules (client-side filter).

**Interactions:**

- Click a rule row to highlight it (local).
- Pin rules to a "Working set" panel (local).
- A small calculator for checksum (client-only helper: enter digits, see sum and mod). Optional.
- Phone layout: sections become an accordion.

**Rules:**

- Large readable tables, sticky header, zebra rows.
- Print/zoom friendly. Players must be able to read rules aloud quickly.
- The analyst never sees the serial or cipher text. Do not add input fields that ask for them.

**Component:** `roles/analyst.js` → `analystBoard()` with `filter`, `pinned`, `notes`, `saveNotes()` (debounced).

### 12.4 Field Agent: hardware deck

**Theme:** amber hazard accents on a dark equipment panel.

**Layout:**

1. Header: "AGENT // hardware deck".
2. **Wire bay:** SVG panel with N wires. Each wire: colour, pattern, numeric/letter label, position index.
3. **Indicator LEDs:** each with label and on/off/blink, plus text state.
4. **Switches:** toggle components with labels.
5. **Keypad:** 0-9, Clear, Submit; display line showing entered digits; attempts-left indicator.
6. **Status line:** last feedback ("Wire 3 cut: strike!").

**Interactions:**

| Action | Behaviour |
|---|---|
| Click/tap a wire | Selects it (highlight + label), opens confirm step |
| Confirm cut | Sends `cut_wire`; control locks until reply |
| Cancel | Clears selection |
| Toggle switch | Sends `toggle_switch` |
| Keypad digits | Client-side buffer (max length from state or 8); sent only on Submit |
| Submit | Opens confirm for OTP, then `keypad_submit` |
| Keyboard | Arrow keys move wire focus; Enter selects; Esc cancels |

**Rules:**

- The confirm step is mandatory for cuts because a cut is irreversible **(Plan: "click-to-cut with a confirm step")**.
- Cut wires are non-interactive and clearly marked.
- Attempts exhausted disables the keypad with a message.
- Wires are SVG with `<title>` and `aria-label` such as "Wire 3, blue, striped, position 3, not cut".

**Component:** `roles/agent.js` → `agentDeck()` with `selectedWire`, `keypadBuffer`, `confirmOpen`, `cutSelected()`, `pressKey()`, `submitCode()`.

### 12.5 Coordinator: radar / power console (4P only)

**Theme:** violet radar, concentric rings, gauge dials.

**Layout:**

1. Header: "COORDINATOR // power & thermal".
2. **Power budget:** two linked sliders (Comms, Vault) that always sum to 100. Moving one adjusts the other. Apply button sends `set_power` (or send on release, debounced).
3. **Thermal gauge:** current heat with safe/warn/danger zones and text value.
4. **Vents:** toggles with labels.
5. **Dead-Man Override:** hold-to-confirm button (about 2 seconds), one use, shows used/available.
6. **Lockout banner** when overheated (countdown from `lockout_ms`).

**Interactions:**

- Sliders: keyboard arrow support, step 5.
- Hold-to-confirm: pointer down starts a progress ring; release early cancels; completing sends `override`. Also supports holding Space/Enter for keyboard users.
- Show requirement hints: "Vault needs 40+ for final OTP" **(Plan example)**, taken from state if the server provides thresholds, otherwise from the how-to text.

**Component:** `roles/coordinator.js` → `coordinatorConsole()` with `comms`, `vault`, `holdProgress`, `startHold()`, `cancelHold()`, `applyPower()`.

### 12.6 Role guard behaviour

If the role partial does not match `$store.session.role` (for example the URL was edited), show `role_guard.html`: "This view belongs to another role." with a button to the user's own view. No data is rendered because none was sent.

---

## 13. Spectator and Replay Specifications

### 13.1 Spectator dashboard (`/spectate/<code>/?token=...`)

**Access:** judge token **(Plan)**, host of the room, or staff. No token and not host/staff: 403 page.

**Layout:**

```
┌──────────────── Metrics strip ────────────────┐
│ Latency | Players online | Redis | Version | ⏱ │
├───────────────┬───────────────────────────────┤
│ Hacker pane   │ Analyst pane                  │
├───────────────┼───────────────────────────────┤
│ Agent pane    │ Coordinator pane (4P) / empty │
├───────────────┴───────────────────────────────┤
│ God View (raw state)   │   Live event feed    │
└─────────────────────────┴─────────────────────┘
```

**Behaviour:**

- Connect read-only socket; never render controls that send actions **(Plan: rejects any `action`)**.
- Panes reuse the same role renderings in a `readonly` mode (no handlers, no focus traps).
- **God View:** pretty-printed raw state with collapsible JSON tree, copy button, and "highlight changes" (diff against previous version).
- **Event feed:** newest first, filter by role or kind, pause/resume auto-scroll.
- **Metrics:** round-trip latency measured by the judge's browser ping/pong **(Plan)**; connected participants; Redis health (from server message `health`); current `version`; time remaining.
- **Multiple judges** supported; no influence on players **(Plan)**.
- Layout optimised for projectors: large type, high contrast, a "presentation mode" toggle that hides the metrics strip and scales text up.
- On game end: show the result banner and a "Open replay" button.
- **Token hygiene:** after the page loads, remove `token` from the visible URL with `history.replaceState` (keep it in memory for the socket). Combined with `Referrer-Policy: no-referrer`, this reduces leakage. If the page is reloaded the token must still be available (store in `sessionStorage` for that tab only).

**Message additions (Proposed):**

```json
{"type": "spectate_state", "version": 41, "views": {"hacker": {...}, "analyst": {...}, "agent": {...}, "coordinator": {...}}, "raw": {...}}
{"type": "health", "redis": "ok", "db": "ok", "participants": 3}
```

### 13.2 Replay (`/replay/<code>/`)

**Access:** participants (after the game ends), judge token, host, staff **(Plan)**. Active games are blocked.

**Recommended approach (Proposed):** the server computes frames using the same `rules.apply` that the live game uses and returns them. The frontend scrubs through frames and does **not** re-implement game rules in JavaScript. This avoids rule duplication and keeps replay trustworthy **(Plan: replayed state must match stored final state)**.

```json
{
  "meta": {"seed": 918273, "mode": "3P", "result": "WON", "duration_ms": 412000},
  "frames": [
    {"seq": 0, "t_ms": 0, "role": null, "action": null, "views": {"hacker": {}, "analyst": {}, "agent": {}}, "raw": {}},
    {"seq": 1, "t_ms": 5300, "role": "agent", "action": "cut_wire", "payload": {"wire_id": 3}, "result": {"correct": true}, "views": {}, "raw": {}}
  ],
  "highlights": [{"seq": 7, "kind": "strike"}, {"seq": 12, "kind": "solve"}],
  "summary": {}
}
```

For long games, the server may send frames in pages or send deltas; the client then applies deltas with a tiny generic JSON patch, still without game logic.

**Layout:**

1. Header: result, seed, duration.
2. **Timeline scrubber:** a slider across `t_ms` with markers for strikes (red), solves (green), near-miss (amber), override (violet) **(Plan: highlight key moments)**. Markers have text alternatives.
3. **Controls:** play/pause, step back/forward, speed (0.5x, 1x, 2x, 4x), jump to next highlight.
4. **View switcher:** tabs for Hacker, Analyst, Agent, Coordinator, God View.
5. **Frame panel:** the selected role's view at that frame (same read-only renderings as spectate).
6. **Action log:** list of actions with the current one highlighted; click a row to jump.
7. **Post-game summary** **(Plan)**: per-role action counts, time per puzzle, mistakes, communication gaps (long idle periods).

**Keyboard:** Space play/pause, Left/Right step, Shift+Left/Right jump highlight, 1-5 switch view.

**Script:** `pages/replay.js` with `frames`, `index`, `playing`, `speed`, `view`, `tick()`, `seek(i)`.

---

## 14. Error, Edge-Case and Overlay Handling

### 14.1 Error pages

| Page | When | Content |
|---|---|---|
| 400 | Malformed request | Message + back |
| 403 | Wrong role view, missing/invalid judge token, not allowed | "You do not have access" + links |
| 404 | Bad or expired room code | "Room not found or expired" + landing link |
| 429 | Rate limited | "Slow down" + retry hint |
| 500 | Server error | Friendly message, no stack traces |
| `ws_closed` | Fatal socket close | Reason by close code, button to retry or go home |

All error pages extend `base.html`, include navigation back to `/`, and avoid leaking internal details.

### 14.2 Connection states (Game page)

| State | Indicator | Controls |
|---|---|---|
| Connecting | "Connecting..." | Disabled |
| Connected | Latency badge | Enabled |
| Reconnecting | Top banner + teammate chips unchanged | Disabled |
| Failed (no retry) | `ws_closed` modal | Disabled |
| Ended | End overlay | Disabled |

### 14.3 Reclaim seat

Scenario: cookie lost, tab closed, or browser changed mid-game.

Flow **(Proposed, aligned with Plan "reconnect and role reclaim by session_key")**:

1. User opens the room code on landing and joins with a nickname.
2. Server detects a held seat. If the session key matches, the user is restored automatically.
3. If it does not match (cookie lost), the join response includes `reclaim_available` with the role and nickname. The UI shows `reclaim_modal.html`: "Rejoin as Analyst (Asha)?"
4. Confirming sends a reclaim request that the server validates by a host approval or by a short reclaim window. Pending state: "Waiting for host approval" with a cancel button.
5. Success redirects to `/play/<code>/`.

Open design decision: how to verify ownership without a cookie (host approval vs. one-time rejoin code). See section 23.

### 14.4 Disconnect policy in the UI

Game continues **(Plan)**. Teammate chip shows "offline" with a timestamp; toast: "Analyst disconnected. They can rejoin." When they return: "Analyst reconnected."

### 14.5 Kicked and host events

- Kicked: blocking modal "The host removed you from the room." then landing.
- Host disconnects: if a new host is assigned, toast + host panel appears for the new host. If the room closes, modal then landing.

### 14.6 Input validation (client-side, mirrors server)

| Field | Rule |
|---|---|
| Nickname | 2-20 chars, trimmed, letters/numbers/space/`_-.`, no HTML |
| Room code | 6 chars from the safe alphabet, uppercase |
| Keypad | Digits only, max length from state |
| Terminal command | Known command list, max 64 chars |
| Power | Integers 0-100, comms + vault = 100 |

Client validation is for UX. The server validates everything again **(Plan)**.

---

## 15. Timer Behaviour

**Rules (Plan):** `expires_at` is the only truth. Clients receive `remaining_ms` every 1-2 seconds and on every state change. The display is interpolated locally between messages and corrected on each clock message.

**Algorithm (`timer.js`):**

```js
let anchorMs = 0;          // server remaining_ms at last sync
let anchorPerf = 0;        // performance.now() at last sync
let raf = null;

export function syncClock(remainingMs) {
  anchorMs = remainingMs;
  anchorPerf = performance.now();
}

export function startTimer(store) {
  const loop = () => {
    const elapsed = performance.now() - anchorPerf;
    store.displayMs = Math.max(0, anchorMs - elapsed);
    raf = requestAnimationFrame(loop);
  };
  cancelAnimationFrame(raf);
  loop();
}

export function stopTimer() { cancelAnimationFrame(raf); }
```

Display and behaviour:

- Format with `formatMs`. Update the DOM text at most once per second even if the loop runs every frame (avoid layout churn).
- Use `performance.now()` (monotonic), never `Date.now()`, so system clock changes do not distort the timer.
- Do not trust the local timer to end the game. At `displayMs === 0`, show "Time's up..." and wait for the server `end` message. If it does not arrive within 3 seconds, re-fetch `/me/` and reconnect to get the snapshot.
- Visibility: when the tab becomes visible again, request/await the next `clock` message. The interpolation already stays correct, but accept the server's value on the next clock.
- Announce 60s, 30s, 10s to screen readers via `announce()`.
- Style thresholds: amber at 60s, red + pulse at 30s, tick sound at 10s (if sound is on).
- A page refresh never changes remaining time because it comes from the server **(Plan acceptance)**.

---

## 16. Sound and Visual Feedback

| Event | Sound | Visual |
|---|---|---|
| Wire cut (correct) | `cut` + `success` | Spark animation, green flash on the wire |
| Wire cut (wrong) / any strike | `strike` | Full-screen red flash, strike icon fills, control shakes |
| Module solved | `success` | Progress segment fills, toast |
| 10 seconds left | `tick` each second | Timer pulses |
| Game won | `success` | End overlay green |
| Game lost | `alarm` | End overlay red |
| Button click | `click` (optional) | None |

Rules:

- Muted by default **(Plan)** with a visible toggle that remembers the choice.
- No sound unless the user has interacted with the page.
- Respect `prefers-reduced-motion`: replace flashes and shakes with a static border highlight.
- Do not strobe: strike flash must not exceed 3 flashes per second (photosensitivity).

---

## 17. Accessibility

**(Plan: keyboard-accessible controls; colour-blind-safe wire patterns.)**

Checklist:

- Everything reachable and operable by keyboard; visible focus ring (`--focus`).
- Logical tab order; skip link to main content.
- Modals trap focus, restore focus on close, close on Esc where non-blocking.
- ARIA: `role="timer"` is not announced every second; use a separate polite live region for milestones. Strikes and results use `role="status"`/`alert`.
- Wires and LEDs have text alternatives; state is never colour-only.
- Contrast AA minimum for text and UI components.
- Touch targets at least 44x44 px.
- Respect `prefers-reduced-motion` and `prefers-color-scheme` (dark by default; no light theme required for MVP).
- High contrast option in settings (thicker borders, larger text).
- Language attribute set on `<html>`.
- Forms: labels tied to inputs, errors linked via `aria-describedby`.
- Test with a screen reader (NVDA or VoiceOver) for landing, lobby and one role view.

---

## 18. Responsive Design

**(Plan: tablet minimum; phones for Analyst and Hacker.)**

| Breakpoint | Layout |
|---|---|
| < 640px (phone) | Single column. Analyst: accordion sections. Hacker: terminal full height, hex feed in a tab. HUD condensed (timer + strikes, rest in a drawer). Agent and Coordinator show a "Best on a tablet or larger" notice but remain usable. |
| 640-1024px (tablet) | Agent deck and Coordinator console fully supported, two-column panels. |
| > 1024px (desktop) | Full layout; spectator dashboard 2x2 grid with God View below. |

Additional rules:

- Support portrait and landscape; Agent deck prefers landscape and prompts a rotation hint.
- Use `dvh` units for full-height layouts to avoid mobile address-bar jumps.
- Avoid hover-only interactions.
- Test on iOS Safari (audio unlock, 100vh quirks, WebSocket backgrounding).

---

## 19. Frontend Security

| Topic | Rule |
|---|---|
| XSS | Never use `x-html`/`innerHTML` with dynamic data. Nicknames, terminal output, event text all go through `x-text`. Django auto-escapes templates; do not use `|safe` on user data. |
| CSRF | All unsafe HTTP requests send `X-CSRFToken` via `csrf.js` **(Plan: CSRF on all forms)**. |
| WebSocket origin | Enforced server-side by `AllowedHostsOriginValidator` **(Plan)**. Client uses `wss://` in production. |
| Secrets | Judge token only appears for the host and for the judge's own URL. Never log it, never put it in analytics, never render it for players. |
| Token leakage | `Referrer-Policy: no-referrer`; `history.replaceState` to strip the token from the URL after load; short or regenerable tokens. |
| Storage | `localStorage` holds only non-sensitive items (nickname, sound preference, analyst notes). No role/host flags used for decisions. |
| CSP | Allow only self plus the pinned Tailwind/Alpine CDN origins (or none if vendored). Prefer vendoring to remove third-party script risk. Note that the Tailwind CDN script requires `unsafe-eval`-free configuration; if CSP blocks it, switch to a build step. |
| Clickjacking | `X-Frame-Options: DENY` / `frame-ancestors 'none'` set server-side. |
| Console | No `console.log` of state in production builds. |
| DevTools check | **(Plan)** Manual and automated test that no role's DOM, network frames or storage contain another role's secrets. |
| Third parties | No trackers. No external fonts unless necessary. |

---

## 20. Performance

- Keep initial JS under roughly 100 KB (excluding CDN libraries). Audio loads lazily.
- Re-render only what changed: bind to specific store fields; avoid replacing the whole `state` object into many watchers (use small computed getters).
- Terminal and event feed: cap rendered items (500 and 50) and use keyed `x-for`.
- Timer text updates once per second, not every frame.
- SVG wire panel: reuse a template, no per-frame DOM creation.
- Avoid layout thrash in the spectator dashboard (four panes updating): batch updates per incoming message with `requestAnimationFrame`.
- Throttle outgoing sends and debounce slider changes (about 150 ms).
- Pause nonessential animations when the tab is hidden.

---

## 21. Testing Strategy

### 21.1 Unit tests (JS, pure modules)

| Module | Cases |
|---|---|
| `util.js` | `formatMs` boundaries (0, 999, 60000), `clamp` |
| `timer.js` | Anchor and interpolation with a mocked `performance.now`, resync correction |
| `store.js` `applyState` | Stale versions ignored, equal version ignored, reset on reconnect |
| `ws-codes.js` | Retry policy per code |
| Hacker command parser | Valid, invalid, history navigation, autocomplete |
| Power sliders | Sum stays 100 |

### 21.2 Component and integration checks

- Landing form validation: invalid code, empty nickname, uppercase forcing.
- Lobby: simultaneous claim race simulated with two browser contexts.
- Role views render from fixture states for every role, including empty and error states.
- No-leak: render each role from a fixture and assert the DOM text does not contain other roles' secret values **(mirrors Plan unit tests on the projector)**.

### 21.3 End-to-end (Playwright, multiple contexts)

| Scenario | Expected |
|---|---|
| Create room, three players join, claim distinct roles, start | All land on `/play/` with correct role views |
| Two players claim the same role at once | Exactly one succeeds, other sees an error |
| Full 3P playthrough using all three roles | Game reaches WON; end overlay appears for all |
| Refresh each window mid-game | View and remaining time restored |
| Kill one socket (offline mode) | Banner shows, then reconnects with snapshot |
| Judge opens link | 4 panes live, events within about 1 second **(Plan)** |
| Open spectate without token | 403 page |
| Player edits URL to another role | `role_guard` / 403 |
| Timeout with no actions | End overlay at expiry **(Plan)** |
| Strike path | Flash, sound toggled state respected, strike count updates |
| 4P: Coordinator does not set power | Game cannot be won |
| Replay of a finished game | Final frame equals the stored final state |

### 21.4 Manual checklist before each demo

- Test on venue-like Wi-Fi and a phone hotspot (WebSocket stability).
- Test tablet landscape and portrait for Agent deck.
- Test mute/unmute and first-gesture audio unlock on iOS.
- Test keyboard-only play of the Agent deck.
- Test colour-blind simulation on the wire panel.
- Open DevTools Network → WS and confirm each role's frames contain only its projection.

### 21.5 Browser matrix

Chrome, Edge, Firefox, Safari desktop; Safari iOS; Chrome Android.

---

## 22. Build Order and Checklists

### 22.1 Build order (matches Plan phases)

| Step | Deliverable | Plan phase |
|---|---|---|
| 1 | `base.html`, `app.css` tokens, `util.js`, `csrf.js`, `api.js`, `store.js`, error pages, echo-socket test page | 0 |
| 2 | `ws.js`, `ws-codes.js`, `auth.js`, `toast.js`, `a11y.js` | 0-2 |
| 3 | Landing, lobby, host panel, `/me/` integration, `room_blocked` | 1 |
| 4 | Game shell, `hud.html`, `timer.js`, reconnect banner, end screen | 2, 4, 5 |
| 5 | Agent deck (most interactive) | 4 |
| 6 | Hacker terminal, Analyst board | 4 |
| 7 | Modals: reclaim, kicked, confirm; `role_guard`; sound | 4, 9 |
| 8 | How-to-play, help drawer, settings | 4 |
| **MVP checkpoint** | 3 people finish a game in 3 windows; refresh restores state | ~Day 12-13 |
| 9 | Spectator dashboard, token flow | 6 |
| 10 | Coordinator console, 4P HUD additions | 7 |
| 11 | Replay page | 8 |
| 12 | Accessibility pass, responsive pass, polish, vendored libs for demo | 9-10 |

Cut order if time runs short **(Plan)**: replay first, then 4P, then polish.

### 22.2 Definition of done per screen

For every page and role view:

- [ ] Renders from fixture data with no console errors
- [ ] Loading, empty, error and disconnected states handled
- [ ] Keyboard operable; focus visible; screen-reader labels present
- [ ] Works at tablet size (and phone for Hacker/Analyst)
- [ ] No use of `x-html`/`innerHTML` with dynamic data
- [ ] No cross-role data in DOM, storage or network frames
- [ ] Controls disable while in flight and recover on error/timeout
- [ ] Refresh restores correct state and time

### 22.3 Frontend definition of done (project level)

- [ ] Three people complete a game from three browsers
- [ ] Each role view shows only its projection (DevTools verified)
- [ ] Timer comes from the server and survives refresh/reconnect
- [ ] Reconnect with banner and snapshot works
- [ ] Judge dashboard is read-only and token-gated
- [ ] RBAC behaviours in section 5 are visible and correct
- [ ] Accessibility checklist in section 17 passed
- [ ] (Stretch) Coordinator view and replay work

### 22.4 Ownership

Frontend owner (Person C in the Plan) builds sections 6-13 and 16-18. Person D (shared) builds spectator, replay, docs and demo script. Backend owners provide the contracts in sections 9 and 10 early so frontend can mock them.

### 22.5 Mock mode (recommended for parallel work)

Create `static/js/dev/mock-server.js`, a fake `GameSocket` that replays fixture states and events, so role UIs can be built before the backend is ready. Enable with `?mock=1` in development only. Remove or disable in production builds.

---

## 23. Open Decisions

| # | Decision | Options | Recommendation |
|---|---|---|---|
| 1 | Final action names and payloads | Section 9.2 list | Freeze with backend by end of Phase 2 |
| 2 | Projected state field names | Section 12.1 | Generate from the final `projector.py`; keep a shared JSON schema |
| 3 | Reclaim verification without a cookie | Host approval, one-time rejoin code, nickname + room code | Host approval for MVP |
| 4 | Judge token transport | Query string (Plan), first WS message | Keep query string per Plan, strip from URL, add `Referrer-Policy`; consider first-message auth later |
| 5 | Replay computation | Server-computed frames vs. client-side rule engine | Server-computed frames |
| 6 | Tailwind CDN vs. build | CDN now, build later | CDN for dev, vendored or built CSS for the demo and for a strict CSP |
| 7 | `client_seq` scope after refresh | Per-connection counter, time-seeded counter | Seed from `Date.now()` and let the server dedupe on `(participant, client_seq)` |
| 8 | Chat | None, text chat in lobby only | None in MVP; voice/chat stays on the roadmap **(Plan: WebRTC roadmap only)** |
| 9 | Persisting nickname uniqueness | Per room | Enforce uniqueness per room on the server |
| 10 | Staff entry point | Admin link only | Admin link only |

---

*End of document.*
