# UI Guide & Role Layouts (Phases 4 & 7)

> **Note:** Real Playwright screenshots (`docs/img/{hacker,analyst,agent,coordinator,judge_coordinator,hud_end}.png`) are generated when running `pytest -m e2e` against a live PostgreSQL + Redis stack (`tests/test_e2e.py`). Below are the structural layouts for each view.

## Common Shell & HUD (`_hud.html`)

```text
+---------------------------------------------------------------------------------------------------+
| PARALLAX [ROLE BADGE] Room: K7M9P2 | (O) 09:42 | Strikes: [X][·][·] | Modules: [■][□] 1/2 | Audio |
+---------------------------------------------------------------------------------------------------+
| [Optional Reconnect Banner: "Reconnecting… your view will refresh automatically."]                |
+-------------------------------------------------------------------+-------------------------------+
|                                                                   | SQUAD PRESENCE                |
|                     ROLE PANEL (8 cols)                           | ● Alice (You)        HACKER   |
|         (Server includes ONLY the active role's partial)          | ● Bob                ANALYST  |
|                                                                   | ● Carol              AGENT    |
|                                                                   +-------------------------------+
|                                                                   | MISSION LOG (aria-live)       |
|                                                                   | HACKER · just now             |
|                                                                   | Hacker ran a terminal command |
+-------------------------------------------------------------------+-------------------------------+
```

## Role Panels

### 1. Hacker (`roles/hacker.html` — green on black)
In `4P`, includes a `SIGNAL: ONLINE | OFFLINE` header pill, offline terminal warning on `insufficient_power`, and a full-panel `SYSTEM LOCKED` thermal lockout overlay with countdown.
```text
+-------------------------------------------------------------------+
| ● HACKER TERMINAL   [SIGNAL: ONLINE] [Wires: pending] [OTP: ...]  |
| PARALLAX NODE TERMINAL v4.0 — Type `help` to begin.               |
| halftruth@node:~$ diag                                            |
| [DIAG] Hardware serial acquired: KX-4821                          |
| halftruth@node:~$ _                                     [ Run ]   |
+----------------------------------+--------------------------------+
| HARDWARE SERIAL (diag)           | INTERCEPTED FEED (scan)        |
| KX-4821                          | HDR: BRV                       |
|                                  | SEG0: DE AD BE EF ... [SYNC]   |
+----------------------------------+--------------------------------+
```

### 2. Analyst (`roles/analyst.html` — blue blueprint grid)
In `4P`, adds an **Ops Manual** tab (seeded Comms/Vault/Auth Reveal thresholds + qualitative heat rules) and a `SYSTEM LOCKOUT` banner during overheats.
```text
+-------------------------------------------------------------------+
| ANALYST BLUEPRINT                [Wires][OTP][Ops Manual][Notes]  |
| Advisory role — you can't touch controls, they can't see your pages |
+-----------------------------------------------+-------------------+
| [1] If the serial's last digit is odd ...     | FIELD MANUAL      |
| [2] (crossed out locally)                     | GLOSSARY          |
| [3] Otherwise, cut the last wire.             | (sticky)          |
+-----------------------------------------------+-------------------+
```

### 3. Field Agent (`roles/agent.html` — amber hardware deck)
In `4P`, shows `VAULT POWER: ONLINE | OFFLINE` and `AUTHORISED | AUTH REQUIRED` header badges, gates the OTP keypad behind a 3-digit Auth Code entry stage (`enter_auth`), and locks out wires + keypad during `SYSTEM LOCKED`. `3P` remains unchanged.
```text
+-------------------------------------------------------------------+
| FIELD HARDWARE DECK      [VAULT POWER: ONLINE] [AUTH REQUIRED]    |
+---------------------------------+---------------------------------+
| WIRE HARNESS                    | AUTH CODE ENTRY / KEYPAD [LED]  |
| [1] ████████████████ red/solid  | [ ○ ] [ ○ ] [ ○ ]               |
| [2] ██ CUT ██       blue/stripe | [ 1 ] [ 2 ] [ 3 ] ... [Ent]     |
+---------------------------------+---------------------------------+
```

### 4. Coordinator Console (`roles/coordinator.html` — cyan radar, 4P only)
```text
+-------------------------------------------------------------------+
| ((•)) COORDINATOR CONSOLE                          [Grid Nominal] |
+---------------------------------------+---------------------------+
| POWER GRID ROUTER                     | REACTOR HEAT   [nominal]  |
| Comms: 40%    |    Vault: 60%         | [||||||]  42.3 / 100      |
| [====o===========================]    | Heating +0.43/s           |
| [20/80][25/75]...[40/60]...[80/20]    | (amber >=60, crit >=85)   |
+---------------------------------------+---------------------------+
| COOLING VENTS (Open 2/2)  | VAULT AUTH CODE   | DEAD-MAN OVERRIDE |
| [V1:OPEN][V2:OPEN][V3:CD] | 1 0 9 (or Locked) | (O) Hold 2s: Ovr  |
+-------------------------------------------------------------------+
```

---

## Replay Viewer (`templates/replay/view.html` — Phase 8)

Accessible post-game via **View replay** (player end screen), **Open replay** (Judge Dashboard), or `/judge/` (`Replay`). Screenshots (`docs/img/replay_{grid,focus,answer_key,summary}.png`) are generated when running `pytest -m e2e` against PostgreSQL + Redis (`tests/test_replay_e2e.py`).

```text
+---------------------------------------------------------------------------------------------------+
| PARALLAX // REPLAY [R8TEST] [4P] [NORMAL] [WON]  [Verified ✓] [Export JSON] [Projector (p)] [ ? ] |
+---------------------------------------------------------------------------------------------------+
| HUD: (O) 08:14 | Strikes [X][·][·] | Modules 2/2 | Transport: |< [* [ ] < Play > *] >| 0.5x..8x  |
| Timeline: [----▶------✕-----⚡-----★-----▲-----■--------------------------------]  [Scrubber ===o==] |
+---------------------------------------------------------------------------------------------------+
| [Replay View] [Post-Game Summary]        | Mode: [Grid] [Focus (1-4 + What did they know?)] [Key] |
+------------------------------------------+--------------------------------------------------------+
| Shared 2x2 Compact Role Panes            | Synchronized Event Log (click to seek, role/tag filter)|
| (Grid / Focus / Side-by-side God View)   | [00:02] strike agent cut wire #1 -> wrong              |
+------------------------------------------+--------------------------------------------------------+
```
