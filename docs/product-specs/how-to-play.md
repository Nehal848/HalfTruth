---
title: "How to Play & Role Hints Spec"
status: verified
owner: product
last_verified: 2026-12-08
verified_by: tests/test_lobby_views.py
source: templates/lobby/how_to_play.html, templates/lobby/roles.html, templates/game/_role_hints.html
---

# How to Play & In-Game Role Hints

- `/how-to-play/` documents the 4-step team workflow, Classic (Wires + OTP) + Mission: System Rescue briefings, interactive role tabs (`hacker`, `analyst`, `agent`, `coordinator`), strike limits (`4 / 3 / 2`), 4P overheat mechanics, and a worked 3P example.
- `/roles/` provides an extended interactive preview of the 4 operator consoles.
- In-game `_role_hints.html` dynamically switches quick hints between **Classic** (`diag`, `scan`, Wires, OTP) and **System Rescue** (live inspection commands, intel dossier, workspace board, facility support).
