# Puzzle Engine Reference (Phase 3)

All puzzle logic lives in `apps/game/puzzles/` and is deterministic from `random.Random(seed)`.

## Difficulty Table

| Difficulty | Wire Count | Conditional Rules (+ Default) | OTP Length | Max Strikes |
|---|---|---|---|---|
| `easy` | 4 | 4 (+1) | 4 digits | 4 |
| `normal` | 5 | 5 (+1) | 6 digits | 3 |
| `hard` | 6 | 6 (+1) | 8 digits | 2 |

## Puzzle A: Wires (`apps/game/puzzles/wires.py`)

- **Roles needed:** `hacker`, `analyst`, `agent`
- **Wires:** `id` (`1..N`), `colour` (`red`, `blue`, `yellow`, `black`, `white`), `pattern` (`solid`, `striped`, `dotted`), `cut` (`bool`).
- **Serial (`AA-NNNN`):** Evaluated by four pure predicates:
  - `last_digit_odd`
  - `has_vowel`
  - `digit_sum_gt_15`
  - `first_letter_in_first_half_of_alphabet`
- **Wire facts:** `more_than_two_red`, `at_least_two_red`, `no_blue`, `exactly_one_yellow`, `last_is_striped`, `first_is_dotted`, `has_black`, `more_than_one_white`.
- **Rule evaluation:** Ordered list of conditional rules followed by a positional default (`first`, `second`, `last`, `second_to_last`). First matching rule whose target resolves wins.
- **Action:** `cut_wire` (`agent` only), payload `{"wire_id": int}`.
  - Correct cut → `status = "solved"`, feedback `{"result": "disarmed"}`.
  - Wrong cut → `strikes += 1`, wire marked cut, feedback `{"result": "wrong"}` (no hints).

## Puzzle B: Cipher / OTP (`apps/game/puzzles/otp.py`)

- **Roles needed:** `hacker`, `analyst`, `agent`
- **Headers:** `ALF`, `BRV`, `CHR`, `DLT`, `ECH`, `FXT`, `GLF`, `HTL`, `IND`.
  Each header maps to a shift pattern in the Analyst's `header_table`:
  - `uniform`: `+k` mod 10 for every digit (`k` in `1..9`)
  - `alternating`: `+k` for even positions, `-k` for odd positions (mod 10)
- **LEDs:** `green`, `amber`, `red`. Analyst's `led_table` maps each LED to a final modifier:
  - `none` (identity)
  - `reverse` (reverse digit string)
  - `add1` (add 1 mod 10 to every digit; `normal`/`hard` only)
- **Decode formula:** `answer = modifier(shift_decode(parse_feed(feed), header_table[header]))`
- **Actions:**
  - `terminal_cmd` (`hacker` only), payload `{"cmd": "diag" | "scan" | "help"}`:
    - `diag` reveals `serial` (`revealed.hacker.serial = True`, private ack only).
    - `scan` reveals `header` + `feed` (`revealed.hacker.feed = True`, private ack only).
    - `help` lists allowed commands.
  - `enter_auth` (`agent`, **4P only**), payload `{"code": "<3-digits>"}`.
    - Must succeed (`auth.status = "ok"`) before `enter_otp` is accepted; does not change `progress.required` (stays `2`).
    - Correct → `auth.status = "ok"`, feedback `{"result": "accepted"}`.
    - Wrong → `strikes += 1`, feedback `{"result": "rejected"}`.
  - `enter_otp` (`agent` only), payload `{"code": "<digits>"}`.
    - Correct → `status = "solved"`, feedback `{"result": "accepted"}`.
    - Wrong → `strikes += 1`, `attempts += 1`, feedback `{"result": "rejected"}`.

## Projection Matrix

| Role | Receives | Never Receives |
|---|---|---|
| `hacker` | `revealed` flags; `serial` (after `diag`), `header` + `feed` (after `scan`), `systems.comms_online` & `locked` (4P) | `wires`, `rulebook`, `header_table`, `led_table`, `led`, `solution`, `answer`, `seed`, thresholds, heat, power split, `auth_code` |
| `analyst` | `rulebook`, `header_table`, `led_table`, `ops_manual` & `systems.locked` (4P) | `serial`, `header`, `feed`, `cipher`, `wires`, `led`, `solution`, `answer`, `seed`, heat, power split, `auth_code` |
| `agent` | `wires`, `led`, `otp_length`, `otp_attempts`, `systems` (`vault_online`, `auth_ok`, `locked`) (4P) | `serial`, `rulebook`, `header_table`, `led_table`, `header`, `feed`, `cipher`, `solution`, `answer`, `seed`, thresholds, heat, power split, `auth_code` |
| `coordinator` | **4P:** `environment` (`power`, extrapolated `heat`, `vents`, `lockout_until_ms`, `override`, gated `auth_code` when `vault >= auth_reveal_vault`) | All Wires/OTP internals (`serial`, `rulebook`, `wires`, `answer`), `ops_manual`, threshold numbers, `seed` |
| `judge` | Full raw `world_state` (`secrets`, `hidden`, `meta`), `thresholds`, `auth_code`, `power_plan`, live environment, full event log | N/A (read-only) |
