"""Phase 5 weekly entropy & garbage-collection scanner."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.docs_check import run_docs_checks  # noqa: E402
from scripts.gc.update_quality_score import main as update_quality_score  # noqa: E402

TODO_RE = re.compile(r"#\s*(TODO|FIXME)\b(.*)$", re.IGNORECASE)
TRACKER_ID_RE = re.compile(r"\b(?:ISS|GAP|ARCH)-\d+\b")


def scan_untracked_todos() -> list[str]:
    """Find TODO/FIXME comments in apps/ and scripts/ lacking a tracker ID."""
    findings: list[str] = []
    for base in ("apps", "scripts"):
        for py in sorted((ROOT / base).rglob("*.py")):
            if "migrations" in py.parts:
                continue
            rel = py.relative_to(ROOT).as_posix()
            for idx, line in enumerate(py.read_text(encoding="utf-8").splitlines(), start=1):
                m = TODO_RE.search(line)
                if m and not TRACKER_ID_RE.search(line):
                    findings.append(f"{rel}:{idx}: untracked {m.group(1).upper()}")
    return findings


def scan_unused_static_files() -> list[str]:
    """Identify CSS/JS files under static/ not referenced in templates or other JS files."""
    corpus = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in [
            *ROOT.joinpath("templates").rglob("*.html"),
            *ROOT.joinpath("static/js").rglob("*.js"),
            *ROOT.joinpath("apps").rglob("*.py"),
        ]
    )
    unused: list[str] = []
    for asset in sorted(ROOT.joinpath("static").rglob("*")):
        if not asset.is_file() or asset.suffix not in {".js", ".css"}:
            continue
        if "vendor" in asset.parts or asset.name in {"input.css", "app.css"}:
            continue
        rel = asset.relative_to(ROOT / "static").as_posix()
        if rel.startswith("js/halftruth/roles/"):
            continue  # loaded dynamically in templates/game/play.html by role name
        if rel not in corpus and asset.name not in corpus:
            unused.append(f"static/{rel}")
    return unused


def scan_unused_templates() -> list[str]:
    """Identify HTML templates not referenced in apps/ or templates/."""
    corpus = "\n".join(
        p.read_text(encoding="utf-8", errors="ignore")
        for p in [*ROOT.joinpath("apps").rglob("*.py"), *ROOT.joinpath("templates").rglob("*.html")]
    )
    unused: list[str] = []
    for tpl in sorted(ROOT.joinpath("templates").rglob("*.html")):
        rel = tpl.relative_to(ROOT / "templates").as_posix()
        if rel.startswith("game/roles/"):
            continue  # loaded dynamically by role name
        if rel not in corpus:
            unused.append(f"templates/{rel}")
    return unused


def run_gc() -> dict[str, object]:
    """Execute full GC scan, refresh QUALITY_SCORE.md, and return structured report."""
    update_quality_score()
    doc_errors, doc_warnings = run_docs_checks()
    untracked_todos = scan_untracked_todos()
    unused_static = scan_unused_static_files()
    unused_templates = scan_unused_templates()

    return {
        "doc_errors": doc_errors,
        "doc_warnings": doc_warnings,
        "untracked_todos": untracked_todos,
        "unused_static": unused_static,
        "unused_templates": unused_templates,
        "total_findings": (
            len(doc_errors) + len(untracked_todos) + len(unused_static) + len(unused_templates)
        ),
    }


if __name__ == "__main__":
    report = run_gc()
    print(json.dumps(report, indent=2))
    raise SystemExit(1 if report["doc_errors"] else 0)
