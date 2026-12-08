# GP-07: Shared Error Codes

Use structured error codes (`RuleError`, `InvalidPayload`, `WSFrameError`, `ActionError`) cleanly—and keep wrong player guesses as state transitions, not exceptions.

## DO
- Return diagnostic feedback (`correct=False`, `strikes += 1`) inside `rules.apply` when a player submits a wrong wire cut, wrong OTP, or wrong System Rescue solution.
- Use documented machine error codes (`bad_message`, `rate_limited`, `not_allowed`, `invalid_payload`, `insufficient_resources`, `challenge_already_solved`, `read_only`) so frontends map them deterministically.
- Keep `docs/generated/error-codes.md` synchronized via `scripts/generate-docs`.

## DON'T
- Never raise unhandled exceptions or HTTP 500s on invalid player guesses or malformed payloads.
- Never invent ad-hoc error string formats outside the shared pipeline and `WSFrameError` classes.
