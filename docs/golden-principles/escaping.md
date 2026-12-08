# GP-06: Escaping & Strict CSP

Every user-supplied string (nicknames, room codes, custom inputs) must be escaped and rendered under strict nonce-based CSP.

## DO
- Render dynamic text in Alpine.js exclusively with `x-text` and Django autoescaping (`{{ value }}`).
- Attach `nonce="{{ request.csp_nonce }}"` to every script tag in templates (`test_security_static.py` checks this).
- Normalize and reject control characters / oversized inputs at boundaries (`apps/lobby/services.py`, `apps/core/ws.py`).

## DON'T
- Never use `|safe`, `mark_safe()`, `x-html`, or unescaped `innerHTML` with user-controlled or external strings.
- Never add external CDN `<script>` or `<link>` tags; vendored assets live in `static/vendor/`.
