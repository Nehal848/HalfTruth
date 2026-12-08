# Frontend Architecture (`FRONTEND.md`)

- **Zero Runtime CDNs:** Tailwind CSS (`v3.4.17` compiled to `static/css/app.css`, extended by `static/css/halftruth.css` and `static/css/rescue.css`), vendored Alpine.js (`static/vendor/alpine.min.js`), and vendored Three.js (`static/vendor/three.min.js`).
- **CSP Enforcement:** Strict nonce-based script policy (`request.csp_nonce`); no inline `<script>` blocks without nonce and zero `x-html` / `|safe` user-text sinks.
- **State Store & Transport:** `static/js/halftruth/store.js` manages WebSocket reconnection with exponential backoff, monotonic `version` guards, `client_seq` persistence, and `soundMgr` / WebRTC voice (`voice.js`).
- **Role Controllers:** `static/js/halftruth/roles/{hacker,analyst,agent,coordinator}.js` drive role-specific DOM actions; solution data is never embedded in client JavaScript.
- **Step Navigation:** `static/js/halftruth/step_nav.js` coordinates Back history cleanly across `/`, `/mission/`, `/session/`, and `/room/<code>/`.
