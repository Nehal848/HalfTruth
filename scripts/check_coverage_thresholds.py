"""Enforce Phase 9 per-module and overall code coverage thresholds from coverage JSON."""

import json
import sys
from pathlib import Path

OVERALL_MIN = 85.0
CRITICAL_MIN_90 = (
    "apps/game/pipeline.py",
    "apps/game/projector.py",
    "apps/replay/engine.py",
    "apps/game/validator.py",
    "apps/game/environment.py",
)
CONSUMERS_MIN_85 = (
    "apps/game/consumers.py",
    "apps/lobby/consumers.py",
    "apps/spectate/consumers.py",
)


def main() -> int:
    report_path = Path(sys.argv[1] if len(sys.argv) > 1 else "coverage.json")
    data = json.loads(report_path.read_text(encoding="utf-8"))
    files = {Path(k).as_posix(): v for k, v in data.get("files", {}).items()}
    total_pct = float(data["totals"]["percent_covered"])

    failures: list[str] = []
    if total_pct < OVERALL_MIN:
        failures.append(f"Overall apps coverage {total_pct:.2f}% < {OVERALL_MIN:.1f}%")

    for target, threshold in [
        *[(m, 90.0) for m in CRITICAL_MIN_90],
        *[(m, 85.0) for m in CONSUMERS_MIN_85],
    ]:
        entry = files.get(target)
        if entry is None:
            failures.append(f"Missing coverage entry for {target}")
            continue
        pct = float(entry["summary"]["percent_covered"])
        if pct < threshold:
            failures.append(f"{target}: {pct:.2f}% < {threshold:.1f}%")

    if failures:
        for f in failures:
            print("FAIL:", f, file=sys.stderr)
        return 1
    print(f"Coverage thresholds passed (overall={total_pct:.2f}%).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
