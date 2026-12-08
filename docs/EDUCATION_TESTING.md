# Education Mode Testing Guide

## Automated Test Suites
Run Education Mode unit, integration, skins, generator, replay, and static security tests locally using SQLite and the in-memory channel layer:

```powershell
$env:DATABASE_URL="sqlite:///:memory:"
$env:REDIS_URL="memory://"
$env:USE_IN_MEMORY_CHANNEL_LAYER="1"
.venv\Scripts\python.exe -m pytest tests/test_education_mode.py tests/test_education_skins.py tests/test_brief_additions.py tests/test_lobby_views.py tests/test_replay_unit.py tests/test_security_static.py -v
```

## Client JS Unit Tests
```powershell
npm test
```

## Coverage Highlights
- `tests/test_education_mode.py`: 3/5/7 gate sequences, all 6 interactive formats, strict Hacker/Analyst/Agent/Coordinator role isolation, 4P review tokens, Relaxed Classroom mode, and Education replay determinism.
- `tests/test_education_skins.py`: JSON skin schema validation across all 5 preset topics, custom-topic generic fallback, and Classic Wires/OTP puzzle solvability invariance.
- `tests/test_brief_additions.py`: `QUESTION_GENERATOR_BACKEND=none` guard, topic safety validation, and host preview/regenerate/remove endpoints.
- `tests/test_security_static.py`: CSP headers/nonces, vendored asset hashes, and zero XSS sinks.
