---
title: "Lobby & Session Flow Spec"
status: verified
owner: product
last_verified: 2026-12-08
verified_by: tests/test_lobby_views.py, tests/test_lobby_services.py
source: apps/lobby/views.py, apps/lobby/services.py, templates/lobby/*.html
---

# Lobby & Session Flow

1. **Step 1 (`/mission/`):** Choose between **Mission: System Rescue** (subject + 3/5/7 length) or **Classic**; stored in `sessionStorage.halftruth_mission`.
2. **Step 2 (`/session/`):** Create room (`POST /room/create/`) picking `3P`/`4P` and `easy`/`normal`/`hard`, or join with a 6-character code (`POST /room/join/`). Share links (`/?code=XXXXXX`) prefill join flow.
3. **Step 3 (`/room/<code>/`):**
   - Live lobby WebSocket (`ws/lobby/<code>/`) syncs seats, role claims (`hacker`, `analyst`, `agent`, `coordinator`), `ready` states, host `3P`/`4P` mode switch, host kick (`lobby.kicked` / `4409`), and match start (`lobby.started`).
   - Host can generate/rotate read-only Spectator/Judge links.
   - Browser WebRTC mic pre-check widget validates audio permissions before launch.
4. **Rate Limits & Safety:** Per-IP room creation caps, strict nickname sanitization (`apps/lobby/services.py`), and active-membership guards.
