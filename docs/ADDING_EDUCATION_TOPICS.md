# Adding Education Topics & Skins

## 1. Add a Curated Question Bank
1. Create `content/banks/<slug>.json` with at least 30 schema-valid questions spanning difficulty tiers `1`, `2`, and `3` (see `docs/QUESTION_SCHEMA.md`).
2. Add `<slug>` to `PRESET_TOPIC_IDS` and register its theme pack in `apps/game/education_bank.py`.

## 2. Add a Presentation Skin
1. Create `apps/game/skins/<slug>.json` following the required schema:
   - `topic`, `serial_label`, `feed_style`
   - `wire_names` (>= 4 entries), `header_names` (>= 4 entries)
   - `terminal_flavour` (`diag` and `scan` strings)
   - `glossary` (list of `{"term": "...", "def": "..."}`)
2. Register `<slug>` in `PRESET_SKIN_TOPICS` in `apps/game/skins_loader.py`.
3. Skins change terminology only—never wire colours, patterns, rules, OTP math, or puzzle solutions.

## 3. Verify
Run:
```bash
pytest tests/test_education_mode.py tests/test_education_skins.py -v
```
