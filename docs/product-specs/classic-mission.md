---
title: "Classic Mission Spec"
status: verified
owner: product
last_verified: 2026-12-08
verified_by: tests/test_puzzles.py, tests/test_environment_and_4p.py
source: apps/game/puzzles/wires.py, apps/game/puzzles/otp.py, apps/game/environment.py
---

# Classic Mission (`mission_type = "classic"`)

## Modules
1. **Wires (`apps/game/puzzles/wires.py`):**
   - Hacker unlocks `serial` via `diag`.
   - Agent describes 4–6 coloured/patterned wires (`red`, `blue`, `yellow`, `black`, `white`; `solid`, `striped`, `dotted`).
   - Analyst applies ordered rulebook rules ("first matching rule wins") and instructs Agent which wire to cut (`cut_wire`).
2. **Cipher / OTP (`apps/game/puzzles/otp.py`):**
   - Hacker unlocks 3-letter `header` + hex-encoded `feed` (`30–39` bytes) via `scan`.
   - Agent holds status `led` colour and keypad (`enter_otp`, plus 3-digit `enter_auth` in 4P mode).
   - Analyst decodes hex digits using header shift table and LED modifier rule.
3. **4P Coordinator Systems (`apps/game/environment.py`):**
   - Power grid slider (`set_power` balancing `comms` vs `vault`), reactor heat gauge, 3 cooling vents (`toggle_vent`, max 2 open, cooldowns), single-use 2s-hold Dead-Man `override`, and encrypted 3-digit `auth_code`.
   - Overheating (`heat >= 100`) triggers `+1` strike and temporary Hacker/Agent action lockout.
