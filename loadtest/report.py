"""Pure-Python load report computation, baseline comparison, and inline SVG HTML rendering."""

import html
import json
import math
import os
import platform
from pathlib import Path
from typing import Any


def detect_hardware_info() -> dict[str, Any]:
    """Capture host CPU, core count, OS, and Python runtime without failing on missing packages."""
    return {
        "os": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "cpu_logical": os.cpu_count() or 1,
        "python": platform.python_version(),
    }


def percentile_summary(samples_ms: list[float]) -> dict[str, float | int]:
    """Compute min, p50, p95, p99, max, and count from latency samples in ms."""
    if not samples_ms:
        return {"min": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0, "n": 0}
    ordered = sorted(float(x) for x in samples_ms)
    n = len(ordered)

    def _pct(p: float) -> float:
        idx = min(n - 1, max(0, math.ceil(p * n) - 1))
        return round(ordered[idx], 2)

    return {
        "min": round(ordered[0], 2),
        "p50": _pct(0.50),
        "p95": _pct(0.95),
        "p99": _pct(0.99),
        "max": round(ordered[-1], 2),
        "n": n,
    }


def evaluate_slos(
    summary: dict[str, Any],
    baseline: dict[str, Any] | None = None,
) -> list[str]:
    """Return a list of SLO or baseline-regression violations (empty when within budget)."""
    failures: list[str] = []
    slos = (baseline or {}).get("slos", {})
    ack_p95_max = float(slos.get("ack_p95_ms_max", 80.0))
    ack_p99_max = float(slos.get("ack_p99_ms_max", 150.0))
    bcast_p95_max = float(slos.get("broadcast_p95_ms_max", 120.0))
    http_p95_max = float(slos.get("http_p95_ms_max", 150.0))

    ack = summary.get("latencies_ms", {}).get("ack", {})
    if ack.get("n", 0) > 0:
        if float(ack.get("p95", 0.0)) > ack_p95_max:
            failures.append(f"ack p95={ack['p95']}ms > SLO {ack_p95_max}ms")
        if float(ack.get("p99", 0.0)) > ack_p99_max:
            failures.append(f"ack p99={ack['p99']}ms > SLO {ack_p99_max}ms")

    bcast = summary.get("latencies_ms", {}).get("broadcast", {})
    if bcast.get("n", 0) > 0 and float(bcast.get("p95", 0.0)) > bcast_p95_max:
        failures.append(f"broadcast p95={bcast['p95']}ms > SLO {bcast_p95_max}ms")

    for http_key in ("http_landing", "http_lobby", "http_replay"):
        stat = summary.get("latencies_ms", {}).get(http_key, {})
        if stat.get("n", 0) > 0 and float(stat.get("p95", 0.0)) > http_p95_max:
            failures.append(f"{http_key} p95={stat['p95']}ms > SLO {http_p95_max}ms")

    errors = summary.get("errors", {})
    total_err = int(errors.get("http", 0)) + int(errors.get("ws", 0))
    if total_err > 0:
        failures.append(
            f"unexpected errors observed: http={errors.get('http', 0)}, ws={errors.get('ws', 0)}"
        )

    # Baseline regression gate (> 20% p95 regression when calibrated baseline recorded)
    recorded = (baseline or {}).get("measured_baseline", {})
    if recorded and recorded.get("calibrated"):
        for metric_name, base_vals in (recorded.get("latencies_ms") or {}).items():
            base_p95 = float(base_vals.get("p95", 0.0))
            curr_p95 = float(summary.get("latencies_ms", {}).get(metric_name, {}).get("p95", 0.0))
            if base_p95 > 0.0 and curr_p95 > base_p95 * 1.20:
                failures.append(
                    f"{metric_name} p95={curr_p95}ms regressed >20% above baseline {base_p95}ms"
                )

    return failures


def _render_bar_svg(latencies: dict[str, dict[str, Any]]) -> str:
    metrics = ["ack", "broadcast", "http_landing", "http_lobby", "http_replay"]
    width = 640
    height = 220
    bar_h = 22
    gap = 16
    left_pad = 120
    chart_w = 460
    max_val = max(
        [10.0]
        + [float(latencies.get(m, {}).get("p99", 0.0)) for m in metrics]
        + [float(latencies.get(m, {}).get("p95", 0.0)) for m in metrics]
    )

    lines = [
        f'<svg viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Latency percentiles (ms)">',
        '<rect width="100%" height="100%" fill="#0a0a0a" rx="8"/>',
    ]
    for idx, m in enumerate(metrics):
        y = 18 + idx * (bar_h + gap)
        stat = latencies.get(m, {})
        p50 = float(stat.get("p50", 0.0))
        p95 = float(stat.get("p95", 0.0))
        w50 = round((p50 / max_val) * chart_w, 1)
        w95 = round((p95 / max_val) * chart_w, 1)
        lines.append(
            f'<text x="12" y="{y + 15}" fill="#d4d4d4" font-family="monospace" font-size="12">{html.escape(m)}</text>'
        )
        lines.append(
            f'<rect x="{left_pad}" y="{y}" width="{w95}" height="{bar_h}" fill="#f59e0b" opacity="0.85" rx="3"/>'
        )
        lines.append(
            f'<rect x="{left_pad}" y="{y}" width="{w50}" height="{bar_h}" fill="#10b981" rx="3"/>'
        )
        lines.append(
            f'<text x="{left_pad + w95 + 6}" y="{y + 15}" fill="#e5e5e5" '
            f'font-family="monospace" font-size="11">p50={p50} / p95={p95} ms</text>'
        )
    lines.append("</svg>")
    return "\n".join(lines)


def render_html_report(summary: dict[str, Any], baseline: dict[str, Any] | None = None) -> str:
    """Render a standalone zero-JS HTML report summarizing load test measurements and SLO status."""
    hw = summary.get("hardware", {})
    latencies = summary.get("latencies_ms", {})
    failures = evaluate_slos(summary, baseline)
    svg = _render_bar_svg(latencies)

    rows = []
    for key, stat in sorted(latencies.items()):
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(key))}</td>"
            f"<td>{stat.get('n', 0)}</td>"
            f"<td>{stat.get('p50', 0)}</td>"
            f"<td>{stat.get('p95', 0)}</td>"
            f"<td>{stat.get('p99', 0)}</td>"
            f"<td>{stat.get('max', 0)}</td>"
            "</tr>"
        )

    status_label = "PASS" if not failures else "FAIL"
    status_color = "#10b981" if not failures else "#ef4444"
    failure_items = "".join(f"<li>{html.escape(f)}</li>" for f in failures)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>HalfTruth Load Test Report</title>
<style>
  body {{ font-family: monospace; background: #111827; color: #f3f4f6; margin: 24px; }}
  table {{ border-collapse: collapse; width: 100%; max-width: 780px; margin-top: 16px; }}
  th, td {{ border: 1px solid #374151; padding: 6px 10px; text-align: right; }}
  th:first-child, td:first-child {{ text-align: left; }}
  th {{ background: #1f2937; }}
</style>
</head>
<body>
  <h1>HalfTruth Load Report — <span style="color:{status_color}">{status_label}</span></h1>
  <p>Target: {html.escape(str(summary.get('base_url', '')))} | Rooms: {summary.get('rooms', 0)} | Duration: {summary.get('duration_s', 0)}s</p>
  <p>Hardware: {html.escape(str(hw.get('processor', 'unknown')))} | {hw.get('cpu_logical', '?')} logical CPUs | {html.escape(str(hw.get('os', '')))}</p>
  <h2>Latency Summary (ms)</h2>
  {svg}
  <table>
    <thead><tr><th>Metric</th><th>n</th><th>p50</th><th>p95</th><th>p99</th><th>max</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
  {"<h2>SLO Failures</h2><ul>" + failure_items + "</ul>" if failures else ""}
</body>
</html>
"""


def load_baseline(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))
