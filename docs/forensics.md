# Judge & Staff Forensics Guide (Phase 8)

How to audit a finished match, verify tamper-evidence, export offline archives, and run tamper demonstrations.

---

## 1. Web Audit Workflow

1. From the **End Screen** (`View replay`), **Judge Dashboard** (`Open replay`), or **Staff Hub** (`/judge/` -> `Replay`), open `/replay/<ROOM_CODE>/`.
2. Inspect the header **Integrity Badge**:
   - **Verified ✓**: `chain=verified`, `replay=verified`, `final_state=match`.
   - **Warning: Engine drift**: Log chain and replay match, but the live generator code differs since the match started (`regeneration=drift`).
   - **Integrity failure ✗**: Click the badge to open **Detected Problems** listing every finding (`chain_broken`, `seq_gap`, `action_rejected_on_replay`, `feedback_mismatch`, `final_state_mismatch`, etc.).
3. Switch between **Grid**, **Focus** (`1`–`4`, with **What did they know?** toggle), and **Answer key** (live frame-by-frame **God View** fetched from `/replay/<code>/frame/<i>.json`).
4. Click **Export JSON** to download `halftruth-replay-<ROOM_CODE>.json` containing the replay bundle, `initial_state`, `final_world_state`, raw event rows with SHA-256 links, and the verification report.

---

## 2. CLI Verification & Archive Export

```bash
# Verify one finished session (exits non-zero on failure)
python manage.py verify_replay ABC123
python manage.py verify_replay ABC123 --json

# Audit all finished rooms in PostgreSQL
python manage.py verify_replay --all

# Export self-verifying forensic archive
python manage.py export_replay ABC123 --out ./archives/ABC123.json
```

Exported files are self-sufficient for offline auditing via Python:

```python
import json
from pathlib import Path
from apps.replay.services import verify_export_payload

report = verify_export_payload(json.loads(Path("archives/ABC123.json").read_text()))
assert report.is_clean
```

---

## 3. Tamper Demonstration (Judge Demo)

1. Play a quick room to completion (`WON` or `LOST`). Open `/replay/<CODE>/` and confirm `Verified ✓`.
2. Corrupt one logged event row directly via SQL (bypassing Django's append-only ORM guards), e.g.:
   `UPDATE game_gameeventlog SET payload = '{"wire_id": 99}' WHERE seq = 2 AND session_id = '...';`
3. Run `python manage.py verify_replay <CODE>` (exits code `1` with `chain_broken` + `feedback_mismatch` / `final_state_mismatch`) and reload `/replay/<CODE>/` in the browser to display the **Integrity failure ✗** badge and problem drawer while preserving inspectable playback.
