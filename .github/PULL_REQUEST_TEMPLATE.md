## Summary
<!-- Short description of what changed and why. -->

## Execution Plan & Docs
- Exec plan link (required if >5 files or rules/projection/pipeline change): `docs/exec-plans/active/...`
- Docs updated: [ ] `docs/` updated  [ ] `scripts/generate-docs` re-run if routes/settings/WS/errors changed

## Engine Version Impact
- `ENGINE_VERSION` bumped? [ ] No (behaviour unchanged)  [ ] Yes (new version + golden/replay tests updated)

## Verification (`scripts/verify`)
Paste the one-line `SUMMARY:` output from `scripts/verify` (or `scripts/verify.ps1`):
```text
SUMMARY: ...
```

## Review Checklist
- [ ] Zero raw `world_state` leaks; projection keys match `tests/architecture/projector_whitelist.json`
- [ ] L1 domain modules stay deterministic (no hidden clock/RNG/DB/HTTP)
- [ ] Layer rules pass (`scripts/arch`)
- [ ] Docs checks pass (`scripts/docs-check`)
- [ ] Screenshots attached for UI changes (N/A if backend-only)
