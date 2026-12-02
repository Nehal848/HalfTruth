# HalfTruth Performance & Load Testing (`T6`)

## Target Service-Level Objectives (SLOs)
Defined in `loadtest/baseline.json` for sustained 4P load (`40` rooms = `160` player WS + `40` spectator WS = `200` concurrent sockets at `1` action/sec/room over `180s`):
- Action -> Ack latency: **p95 <= 80 ms**, **p99 <= 150 ms**
- Teammate state broadcast fan-out: **p95 <= 120 ms**
- HTTP latency (`/`, `/room/<code>/snapshot/`, `/replay/<code>/`): **p95 <= 150 ms**
- Unexpected 5xx / WS error rate: **0%**
- CI regression gate: **<= +20%** p95 regression vs `measured_baseline` once calibrated

## Running the Load Harness
Against a live Daphne/Compose stack (note: override `WS_MAX_CONCURRENT_PER_IP` and `WS_NEW_PER_MIN_PER_IP` on the target test instance when running from a single generator host):

```bash
python -m loadtest.harness \
  --base-url http://127.0.0.1:8000 \
  --rooms 40 \
  --mode 4P \
  --duration 180 \
  --actions-per-sec 1.0 \
  --spectators-per-room 1 \
  --json-out loadtest-summary.json \
  --html-out loadtest-report.html \
  --enforce-slo
```

## Offline-Measured Payload Budgets (4P Hard, Seed `20260909`)
Enforced via `tests/test_reliability.py::test_payload_byte_budgets`:

| Payload | Measured Size | Max Budget |
|---|---|---|
| `hacker` state projection | **473 bytes** | 8,192 bytes |
| `analyst` state projection | **3,453 bytes** | 8,192 bytes |
| `agent` state projection | **1,349 bytes** | 8,192 bytes |
| `coordinator` state projection | **741 bytes** | 8,192 bytes |
| `judge_state` broadcast (`views` + `full` + `answer_key`) | **11,596 bytes** | 40,960 bytes |

## Host Environment & Measurement Status
- **Local dev workstation hardware:** `13th Gen Intel(R) Core(TM) i5-13450HX`, `10` cores (`16` logical processors), `7.69 GB` RAM, Windows 11 (`Microsoft Windows NT 10.0.26200.0`).
- **Live Compose benchmark status:** `loadtest/baseline.json` starts with `"calibrated": false` on this host because local Docker Desktop / PostgreSQL / Redis could not run (`C:` drive has 0 bytes free). Calibrate `measured_baseline` in CI/Linux Docker before gating builds on the +20% delta threshold.
