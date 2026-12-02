# Coordinator Role & 4-Player Mode (Phase 7)

In `4P` mode, the **Coordinator** controls shared power routing and reactor thermal cooling, unlocking subsystems needed by Hacker and Field Agent while preventing thermal overheats. `3P` gameplay remains completely unchanged.

---

## 1. 4P Information Matrix

| Role | Environment / Auth Data Seen | Explicitly Hidden |
|---|---|---|
| **Coordinator** | `power` (`comms`/`vault`), live extrapolated `heat` (`value`, `rate_per_s`, `at_ms`), `vents` (1–3 open state & cooldowns), `lockout_until_ms`, `override.available`, and `auth_code` **only while** `vault >= auth_reveal_vault` | Seeded thresholds (`ops_manual`), Wire rulebook/serial/wires, OTP tables/cipher/answer |
| **Analyst** | `ops_manual` (`hacker_terminal_comms`, `otp_vault`, `auth_reveal_vault` + qualitative rules), `systems.locked`, `lockout_until_ms` | Live power split, heat value/rate, `auth_code`, `ENV_CONFIG` numerical constants |
| **Hacker** | `systems.comms_online` (bool), `systems.locked`, `lockout_until_ms` | Threshold numbers, `vault_online`, heat, power split, `auth_code` |
| **Agent** | `systems.vault_online` (bool), `systems.auth_ok` (bool), `systems.locked`, `lockout_until_ms` | Threshold numbers, `comms_online`, heat, power split, `auth_code` |
| **Judge (Read-Only)** | Everything: full `world_state`, `thresholds`, `auth_code`, `power_plan`, live `environment` | N/A |

---

## 2. Subsystems & Deterministic Physics

### Power Grid
- `comms + vault = 100`, where `comms` ranges `20..80` in steps of `5`. Starts `50/50`.
- `set_power` rate-limited to `ENV_COORDINATOR_ACTION_MIN_INTERVAL_MS` (`400 ms`) per participant.

### Piecewise-Linear Heat Model
```text
rate_per_s = base_rate + vault_rate * (vault / 100) - vent_cooling * open_vents
heat(t)    = clamp(heat_at + rate_per_s * (t - at_ms) / 1000, 0, overheat_at)
```
- Every accepted **Hacker** or **Agent** action adds instant `action_heat` (rejected actions add zero heat).
- Changing power, toggling a vent, or using Dead-Man Override settles heat up to `now_ms` first.
- Coordinator actions **never** add `action_heat` and remain active during thermal lockouts.

### Cooling Vents & Dead-Man Override
- **Vents (1–3):** At most `max_open_vents` (`2`) vents can remain open simultaneously (`vent_limit`). Every open or close starts a per-vent `vent_cooldown_s` cooldown (`vent_cooldown`).
- **Overheat:** When `heat >= 100` (`overheat_at`), `strikes += 1`, heat resets to `reset_to`, and a `lockout_s` thermal lockout rejects all Hacker and Agent actions (`system_locked`).
- **Dead-Man Override:** One use per game (`override_used`), allowed only while `heat < override_max_heat_to_use` (`override_unsafe`). Extends `expires_at` by `override_bonus_s` (bounded by `GAME_MAX_TOTAL_EXTENSION_SECONDS`) and adds instant `override_heat`.

---

## 3. Seeded Thresholds & Dependency Chain

Per game (`Random(f"{seed}:env")`):
- `hacker_terminal_comms` ∈ `{40, 45, 50, 55}` — gates `terminal_cmd` (`diag`, `scan`; `help` and `cut_wire` are never gated)
- `otp_vault` ∈ `{40, 45, 50, 55}` — gates `enter_auth` and `enter_otp`
- `auth_reveal_vault` ∈ `{60, 65, 70, 75}` — gates visibility of `secrets.auth_code` on Coordinator's console
- Constraint: `hacker_terminal_comms + otp_vault <= 100` (a dual-working split always exists).

### Worked Example Timeline (Seed 42, Normal: `htc=40`, `ov=40`, `arv=75`)
1. `t=2.0s` Coordinator opens Vent 1 and Vent 2 (`cooldown=12s` each) to turn net cooling negative (`-0.20/s` at 50/50).
2. `t=9.9s` Coordinator shifts power to `25% Comms / 75% Vault` (`vault >= 75` satisfied). Console reveals the 3-digit Auth Code (`109`).
3. `t=14.7s` Coordinator restores balance to `40% Comms / 60% Vault` (satisfies both `comms >= 40` and `vault >= 40`).
4. `t=20.0s–29.0s` Hacker runs `diag` and `scan`; Analyst evaluates wire & OTP cipher; Agent cuts wire `#2`.
5. `t=34.3s` Agent enters 3-digit auth code (`109`) → `AUTHORISED`.
6. `t=39.1s` Agent enters decoded OTP → Mission **WON** (`0` strikes, `0` overheats).

---

## 4. Analyst Ops Manual Format

The Analyst's **Ops Manual** tab projects exact seeded integer thresholds and qualitative system rules:
- Numeric values included: ONLY `hacker_terminal_comms`, `otp_vault`, `auth_reveal_vault`.
- Quantitative cooling rates, cooldown seconds, `action_heat`, and reset temperatures are intentionally omitted so the Coordinator stays the sole thermal instrument operator.
