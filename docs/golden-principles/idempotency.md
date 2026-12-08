# GP-05: Idempotency (`client_seq`)

Network retries and reconnect bursts must never apply a player move or strike twice.

## DO
- Require a monotonic positive integer `client_seq` on every WebSocket `action` frame.
- Store `(participant_id, client_seq)` ack results in `apps/game/models.py` / `pipeline.py` so retries return the original ack cleanly.
- Advance client sequence numbers in `static/js/halftruth/store.js` and persist across page refreshes.

## DON'T
- Never execute `rules.apply` when `client_seq` has already been processed for that participant.
- Never ignore duplicate-submission guards (`isBusy`) on action buttons.
