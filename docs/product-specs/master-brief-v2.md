---
title: "Master Brief v2 (Reconstructed from Repo Specs)"
status: verified
owner: product
last_verified: 2026-12-08
verified_by: README.md, HalfTruth_Implementation_Plan.md, docs/SYSTEM_RESCUE_PLAN.md
source: docs/references/source-docs/README.md
---

# HalfTruth Master Specification Summary

> Note: The standalone external `Master Project Prompt v2` file was not provided in the workspace ([ADR-001](../design-docs/decisions.md#adr-001-missing-companion-documents-2026-12-08)). This spec captures the exact verified rules from [README.md](../../README.md), [HalfTruth_Implementation_Plan.md](../../HalfTruth_Implementation_Plan.md), and [docs/SYSTEM_RESCUE_PLAN.md](../SYSTEM_RESCUE_PLAN.md).

## Core Premise ("One truth. Many halves.")
- Cooperative 3-player (**Hacker**, **Analyst**, **Field Agent**) or 4-player (**+ Coordinator**) real-time escape-room engine.
- Strict asymmetric knowledge: no player sees the full puzzle; solving requires live verbal/voice coordination before `expires_at` or `max_strikes` (`easy: 4`, `normal: 3`, `hard: 2`).
- Active playable modes on `/mission/`: **Mission: System Rescue** and **Classic** ([ADR-002](../design-docs/decisions.md#adr-002-classic-mission-system-rescue-as-active-ui-modes-2026-12-08)).
