# 4P Environment Balance Report (Phase 7 Step 9)

## 1. Final `ENV_CONFIG` Settings

All difficulty profiles start from `ENV_DEFAULTS` in [base.py](file:///d:/HalfTruth/config/settings/base.py). Only `easy` required tuning (`<= ±20%`, strictly inside the `±25%` tuning band) so an uncoordinated/sloppy Coordinator would not squeeze past the 14-minute timeout window above the 60% cap. `normal` and `hard` remain at exact default values.

| Parameter | `easy` (Default → Tuned) | `normal` (Default) | `hard` (Default) |
|---|---|---|---|
| `heat_start` | `10` | `20` | `25` |
| `base_rate` | `0.35` → **`0.42`** (+20.0%) | `0.50` | `0.60` |
| `vault_rate` | `0.60` → **`0.72`** (+20.0%) | `0.80` | `1.00` |
| `vent_cooling` (each) | `0.55` → **`0.48`** (-12.7%) | `0.55` | `0.50` |
| `max_open_vents` | `2` | `2` | `2` |
| `vent_cooldown_s` | `10` | `12` | `15` |
| `action_heat` | `1.5` | `2.0` | `2.5` |
| `overheat_at` | `100` | `100` | `100` |
| `reset_to` | `50` | `55` | `60` |
| `lockout_s` | `6` | `8` | `10` |
| `override_bonus_s` | `45` | `40` | `30` |
| `override_heat` | `20` | `25` | `30` |
| `override_max_heat_to_use` | `75` | `70` | `65` |

---

## 2. Simulation Methodology

Command executed:
```bash
python manage.py balance_report --seeds 300
```

For each difficulty (`easy` 840s, `normal` 720s, `hard` 600s), 300 valid seeded 4P worlds (`base_seed=1000..1299`) were simulated deterministically against a virtual clock using the real `rules.prepare` / `rules.apply` / `environment.settle` code path ([bot.py](file:///d:/HalfTruth/apps/game/bot.py), [balance_report.py](file:///d:/HalfTruth/apps/game/management/commands/balance_report.py)):

- **`competent`:** Opens cooling vents early, routes power to reveal `auth_code`, restores comms & vault, triggers `diag`/`scan`/`cut_wire`/`enter_auth`/`enter_otp`, and uses Dead-Man Override when time is low & heat safe (~4s virtual reaction pacing).
- **`idle`:** Coordinator sends zero actions; Reactor sits at `50/50` with closed vents while Hacker/Agent only act if `50/50` permits.
- **`sloppy`:** Coordinator makes random power swaps & vent toggles (~12s human pacing) while Hacker/Agent only make opportunistic progress when thresholds & lockouts happen to align.

---

## 3. Observed 300-Seed Results & Targets

Targets:
- **Competent:** win rate ≥ 95%, avg overheats ≤ 0.300, avg finish time ≤ 70%
- **Idle Coordinator:** loss rate ≥ 95%
- **Sloppy Coordinator:** win rate ≤ 60%

| Difficulty | Strategy | Win % | Loss % | Avg Overheats | Avg Finish % | Outcome Breakdown | Target Met |
|---|---|---:|---:|---:|---:|---|---|
| `easy` | `competent` | **100.0%** | 0.0% | **0.000** | **4.5%** | `completed: 300` | Yes |
| `easy` | `idle` | 0.0% | **100.0%** | 4.000 | 37.0% | `strikes: 300` | Yes |
| `easy` | `sloppy` | **54.7%** | 45.3% | 2.110 | 70.0% | `completed: 164, timeout: 63, strikes: 73` | Yes |
| `normal` | `competent` | **100.0%** | 0.0% | **0.000** | **5.2%** | `completed: 300` | Yes |
| `normal` | `idle` | 0.0% | **100.0%** | 3.000 | 26.5% | `strikes: 300` | Yes |
| `normal` | `sloppy` | **31.3%** | 68.7% | 2.247 | 63.4% | `strikes: 175, completed: 94, timeout: 31` | Yes |
| `hard` | `competent` | **100.0%** | 0.0% | **0.000** | **6.3%** | `completed: 300` | Yes |
| `hard` | `idle` | 0.0% | **100.0%** | 2.000 | 17.8% | `strikes: 300` | Yes |
| `hard` | `sloppy` | **2.3%** | 97.7% | 1.973 | 32.1% | `strikes: 293, completed: 7` | Yes |
