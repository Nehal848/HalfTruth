# Education Mode Progress

| Phase | Area | Status | Notes / Verification |
|---|---|---|---|
| E1 | Architecture inspection | Complete | Reuses `GameSession`, `pipeline.py`, `projector.py`, `replay`, `spectate` |
| E2 | Mission configuration | Complete | `/mission/`, `/session/`, `mission_type=education`, preset & custom validation |
| E3 | Sequential gate engine | Complete | `apps/game/sequence.py` & `education_rounds.py` (3 / 5 / 7 rounds) |
| E4 | Topic skins | Complete | `apps/game/skins/{networking,cybersecurity,python,biology,history}.json` & `skins_loader.py` |
| E5 | Curated question banks | Complete | >=30 validated questions per topic in `content/banks/*.json` |
| E6–E8 | Quiz plugin, projections, hints & tokens | Complete | 6 interactive formats, Hacker `hint`, Coordinator 4P `review_token` |
| E9 | Custom topic generator interface | Complete | `quiz_generator.py` (`none` default), host preview/regenerate/remove APIs |
| E10–E11 | Frontend, Judge & Replay | Complete | Role screens, `_atlas_beats.html`, `_end_screen.html`, Judge & deterministic replay |
| E12–E13 | Tests & Documentation | Complete | Unit/skin/replay/security suites and `docs/EDUCATION_*.md` guides |
