# Forensic Replay Architecture & Contract (Phase 8)

PARALLAX provides deterministic, read-only forensic replay of finished (`WON` / `LOST`) games in [apps/replay/](file:///d:/HalfTruth/apps/replay/).

---

## 1. Replay Engine Contract (`apps/replay/engine.py`)

Replay is strictly **pure and side-effect free**: zero DB writes, zero Channels broadcasts, zero wall-clock reads, and zero runtime randomness.

### Event Classes (`apps/replay/classify.py`)
| Class | Actions | Folding Rule |
|---|---|---|
| `input` | `cut_wire`, `enter_auth`, `enter_otp`, `terminal_cmd`, `power_set`/`set_power`, `toggle_vent`/`vent_toggled`, `override`/`override_used` | Re-runs `rules.can_perform`, `rules.validate_payload`, and `rules.apply` with `ActionContext(now_ms=started_ms + at_ms, ...)`; calls `rules.prepare` both before and after apply. Reports `action_rejected_on_replay` or `feedback_mismatch` on discrepancy. |
| `derived` | `env_overheat`, `env_lockout_end` | Not executed directly; produced analytically by `rules.prepare` / `environment.settle` and compared **as multisets** of `(action_type, at_ms)` against logged derived rows (`derived_missing_in_log` / `derived_extra_in_log`). Unlogged derived events still emit synthetic frames (`seq: null`). |
| `recorded` | `game_started`, `deadline_extended`, `deadline_shortened`, `game_ended`, `game_expired` | Tracks `deadline_segments`, verifies override bonus and `STRIKE_TIME_PENALTY_SECONDS`, runs pre-end `settle` (capped at `expires_ms` for `timeout`), and terminates the fold. |

### Ordering & Delta Encoding
1. Events are normalized in `seq` order to fill `at_ms = null` from the last known event time (default `0`), then folded in `(at_ms, seq)` order.
2. Each frame runs `projector.project(state_after, role, ...)` via [projector.py](file:///d:/HalfTruth/apps/game/projector.py) and strips ephemeral per-request keys (`version`, `timing`, `environment.server_t`).
3. **Delta encoding:** Frame `0` contains all role views; subsequent frames include a role key only when its canonical JSON view changed (`expand_frame_views` reconstructs full frames).
4. `frame_state(result, i)` reconstructs full authoritative `world_state` (with secrets) at any frame index from checkpoints cached every `25` frames.

---

## 2. Tamper-Evident Hash Chain & Verification Scope

Every `GameEventLog.append` (inside the locked `select_for_update()` transaction) computes:

```text
hash = sha256_hex(prev_hash + canonical_json({seq, role, action_type, payload, result, at_ms}))
```

with `prev_hash = "0" * 64` for `seq == 1` ([canonical.py](file:///d:/HalfTruth/apps/game/canonical.py), [models.py](file:///d:/HalfTruth/apps/game/models.py)).

`verify_replay()` runs four checks returning `VerificationReport`:
1. `chain`: `"verified"` | `"broken"` (SHA-256 chain linkage + contiguous `seq` `1..N`).
2. `replay`: `"verified"` | `"failed"` (zero problems from `replay()` + `game_ended` status/reason consistency).
3. `final_state`: `"match"` | `"mismatch"` (canonical JSON equality between replayed `final_state` and stored `GameSession.world_state`).
4. `regeneration`: `"match"` | `"drift"` | `"skipped"` (informational comparison between `generate_state(meta.final_seed)` and `initial_state`; skipped when `engine_version != settings.ENGINE_VERSION`; `"drift"` warns without failing overall verification).

### Honest Limits of the Integrity Guarantee
- The hash chain proves **internal consistency and append order** from initial migration / game start forward: any SQL alteration of payloads, results, timestamps, roles, gaps, or deletions after writing breaks the chain or mismatches `final_state`/`game_ended`.
- Pre-Phase-8 backfilled rows ([0004_backfill_replay_chain.py](file:///d:/HalfTruth/apps/game/migrations/0004_backfill_replay_chain.py)) prove ordering and integrity only from migration execution time forward.
- The chain does **not** protect against an adversary with direct superuser PostgreSQL write access who rewrites both historical rows **and** recomputes every subsequent `hash`/`prev_hash`, `initial_state`, and `world_state`. External anchoring (publishing `head_hash` to an append-only ledger or object store WORM bucket on `game_ended`) is straightforward future hardening.

---

## 3. Access Control & Post-Game Reveal Policy

Replay **exposes secrets post-game** (Answer Key, God View `/frame/<i>.json`, `export.json`). Therefore:
- **Unfinished games (`WAITING`, `ACTIVE`):** Return **HTTP 409** (`"Replay opens when the game ends."`) to authorized callers; **HTTP 404** to strangers (preventing room-existence enumeration).
- **Authorized visitors (`can_view_replay`):**
  1. Participant of that exact `GameSession` (matching Django `session_key`).
  2. Holder of the session's `judge_token` via `?token=`, `X-Judge-Token`, or Django session fallback (throttled per IP via Phase 6 brute-force protection).
  3. Authenticated Django `is_staff` users.
- **No secrets in HTML:** `/replay/<code>/` HTML returns only `{roomCode, dataUrl, frameUrlTemplate, exportUrl}`; JS moves `?token=` into `sessionStorage` and strips the query string via `history.replaceState`. All replay views set `Referrer-Policy: no-referrer` and `X-Robots-Tag: noindex`.

---

## 4. Bundle Schema, Summary Constants & Size Budget

`GET /replay/<code>/data.json` returns:
`{meta, players, integrity, frames, highlights, summary, answer_key, deadline_segments}` (cached in Redis at `halftruth:replay:<session_id>:<head_hash>`, conditional `ETag` / `304`, gzipped via `GZipMiddleware`). A 200-event 4P game stays well below the **300 KB gzipped** budget.

### Settings & Analytics Constants
| Setting | Default | Purpose |
|---|---|---|
| `ENGINE_VERSION` | `"1"` | Stored on `GameSession` at start for regeneration drift checks |
| `REPLAY_IDLE_GAP_SECONDS` | `15` | Threshold for heuristic communication-gap detection (`estimated: true`) |
| `REPLAY_NEAR_MISS_HEAT` | `90` | Reactor heat threshold emitting `near_miss` highlights when < `overheat_at` |
| `REPLAY_CACHE_TTL` | `3600` | Redis TTL in seconds for cached replay bundles |
| `REPLAY_MAX_FRAMES` | `2000` | Maximum allowed frames before HTTP `413` (`ReplayTooLarge`) |
| `REPLAY_RATE_LIMIT_PER_MIN` | `60` | Per-IP/session requests per minute on replay data endpoints (`429`) |
| `FINISHED_SESSION_RETENTION_DAYS` | `30` | Retention window for finished sessions deleted by `cleanup_rooms` |

Heuristic summary fields (`communication_gaps`, role `longest_idle_ms`, module `decision_latency_ms`) are explicitly marked as **estimates** in API responses, UI labels, and code comments.
