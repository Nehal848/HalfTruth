# Education Question Schema

Curated preset question banks live in `content/banks/<topic>.json` (minimum 30 validated questions per topic across difficulty tiers 1–3).

## Curated JSON Fields
```json
{
  "id": "networking_001",
  "topic": "Networking",
  "type": "mcq",
  "difficulty": 1,
  "stem": "Which protocol securely transfers web pages?",
  "options": ["FTP", "HTTP", "HTTPS", "SMTP"],
  "correct_index": 2,
  "explanation": "HTTPS protects web communication using encryption.",
  "hacker_clue": "Look for the secure version of HTTP.",
  "source": "curated",
  "reviewed": true
}
```
Legacy compact keys (`q`, `c`, `o`, `a`, `exp`) are also normalized by `apps/game/education_bank.py`.

## Validation Rules (`validate_question`)
- `type`: `"mcq"` (4 unique options, `1..60` chars each) or `"truefalse"` (`["True", "False"]`).
- `stem`: trimmed string, `10..200` characters, unique per bank.
- `clue` / `hacker_clue`: trimmed string, `3..120` characters.
- `explanation`: trimmed string, `10..300` characters.
- `correct_index`: integer in `0..3` (`0..1` for `truefalse`).
- Zero URLs (`http://`, `https://`, `www.`), zero HTML/markup tags, and zero control/format Unicode characters.
- Generated questions always enter with `"source": "generated"` and `"reviewed": false`.
