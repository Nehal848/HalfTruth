"""Phase 3 knowledge-base & generated-documentation linter."""

from __future__ import annotations

import re
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.generate_docs import write_generated_docs  # noqa: E402

LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
CODE_PATH_RE = re.compile(
    r"`((?:apps|config|scripts|templates|static|tests|content)/[A-Za-z0-9_./\-]+\.(?:py|md|html|js|css|json|sh|ps1|yml))`"
)
DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
REQUIRED_FRONT_MATTER = ("status", "owner", "last_verified", "verified_by", "source")


def _slugify_heading(text: str) -> str:
    clean = re.sub(r"`([^`]+)`", r"\1", text.strip().lower())
    clean = re.sub(r"[^\w\s-]", "", clean)
    return re.sub(r"\s+", "-", clean)


def _heading_anchors(md_path: Path) -> set[str]:
    anchors: set[str] = set()
    for line in md_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
            anchors.add(_slugify_heading(heading))
    return anchors


def run_docs_checks(today: date | None = None) -> tuple[list[str], list[str]]:
    """Return `(errors, warnings)` across the entire documentation harness."""
    ref_today = today or date.today()
    errors: list[str] = []
    warnings: list[str] = []

    agents_path = ROOT / "AGENTS.md"
    arch_path = ROOT / "ARCHITECTURE.md"
    if not agents_path.exists():
        errors.append(
            "Missing AGENTS.md at repository root. Create AGENTS.md (<=120 lines) per Phase 1."
        )
        return errors, warnings
    if not arch_path.exists():
        errors.append(
            "Missing ARCHITECTURE.md at repository root. Create ARCHITECTURE.md (<=150 lines)."
        )
        return errors, warnings

    agents_lines = agents_path.read_text(encoding="utf-8").splitlines()
    if len(agents_lines) > 120:
        errors.append(
            f"AGENTS.md is {len(agents_lines)} lines (hard limit 120). Keep AGENTS.md as a short map and move detail into docs/."
        )
    arch_lines = arch_path.read_text(encoding="utf-8").splitlines()
    if len(arch_lines) > 150:
        errors.append(
            f"ARCHITECTURE.md is {len(arch_lines)} lines (hard limit 150). Keep ARCHITECTURE.md concise and link to docs/design-docs/."
        )

    # 1. BFS reachability & relative link validation starting from root entrypoints
    seed_files = [agents_path, arch_path]
    if (ROOT / "skills/index.md").exists():
        seed_files.append(ROOT / "skills/index.md")
    visited: set[Path] = set()
    queue: list[Path] = [p.resolve() for p in seed_files]

    strict_anchor_roots = (
        (ROOT / "AGENTS.md").resolve(),
        (ROOT / "ARCHITECTURE.md").resolve(),
        (ROOT / "docs/design-docs").resolve(),
        (ROOT / "docs/product-specs").resolve(),
        (ROOT / "docs/architecture").resolve(),
        (ROOT / "docs/golden-principles").resolve(),
    )

    while queue:
        cur = queue.pop(0)
        if cur in visited or not cur.exists():
            continue
        visited.add(cur)
        if cur.suffix.lower() != ".md":
            continue
        raw_txt = cur.read_text(encoding="utf-8")
        txt = re.sub(r"```.*?```", "", raw_txt, flags=re.S)
        check_anchors = (
            cur == strict_anchor_roots[0]
            or cur == strict_anchor_roots[1]
            or any(r in cur.parents for r in strict_anchor_roots[2:])
        )
        for target in LINK_RE.findall(txt):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            if target.startswith("file:///d:/HalfTruth/"):
                target = "/" + target.removeprefix("file:///d:/HalfTruth/")
            elif target.startswith("file://"):
                continue
            path_part, _, anchor = target.partition("#")
            if not path_part:
                continue
            resolved = (
                (ROOT / path_part.lstrip("/")).resolve()
                if path_part.startswith("/")
                else (cur.parent / path_part).resolve()
            )
            if not resolved.exists():
                rel_src = cur.relative_to(ROOT).as_posix()
                errors.append(
                    f"Broken link in {rel_src}: target '{target}' does not exist on disk. Fix or remove the link."
                )
                continue
            if resolved.suffix.lower() == ".md" and resolved not in visited:
                if (
                    (ROOT / "docs").resolve() in resolved.parents
                    or (ROOT / "skills").resolve() in resolved.parents
                    or resolved in (agents_path.resolve(), arch_path.resolve())
                ):
                    queue.append(resolved)
            if anchor and check_anchors and resolved.suffix.lower() == ".md":
                if anchor.lower() not in _heading_anchors(resolved):
                    rel_src = cur.relative_to(ROOT).as_posix()
                    errors.append(
                        f"Missing heading anchor in {rel_src}: '#{anchor}' not found in '{path_part}'."
                    )

    # Check reachability of every docs/**/*.md file
    docs_root = ROOT / "docs"
    for md_file in sorted(docs_root.rglob("*.md")):
        if md_file.resolve() not in visited:
            rel_doc = md_file.relative_to(ROOT).as_posix()
            errors.append(
                f"Unlinked doc {rel_doc}: every document under docs/ must be reachable from an index file (AGENTS.md -> docs/*/index.md)."
            )

    # 2. Front matter + freshness checks on docs/design-docs/ and docs/product-specs/
    for folder_rel in ("docs/design-docs", "docs/product-specs"):
        for md_file in sorted((ROOT / folder_rel).glob("*.md")):
            txt = md_file.read_text(encoding="utf-8")
            rel = md_file.relative_to(ROOT).as_posix()
            if not txt.startswith("---\n"):
                errors.append(
                    f"Missing YAML front matter in {rel}. Required fields: {', '.join(REQUIRED_FRONT_MATTER)}."
                )
                continue
            parts = txt.split("---\n", 2)
            if len(parts) < 3:
                errors.append(f"Malformed front matter closing delimiter in {rel}.")
                continue
            meta = {}
            for line in parts[1].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"').strip("'")
            missing = [k for k in REQUIRED_FRONT_MATTER if not meta.get(k)]
            if missing:
                errors.append(
                    f"Doc {rel} is missing required front-matter field(s): {', '.join(missing)}."
                )
            lv = meta.get("last_verified")
            if lv:
                try:
                    lv_date = datetime.strptime(lv, "%Y-%m-%d").date()
                    age_days = (ref_today - lv_date).days
                    if age_days > 90:
                        errors.append(
                            f"Stale doc {rel}: last_verified={lv} is {age_days} days old (>90d limit). Re-verify against code and update front matter."
                        )
                    elif age_days > 60:
                        warnings.append(
                            f"Aging doc {rel}: last_verified={lv} is {age_days} days old (>60d warning)."
                        )
                except ValueError:
                    errors.append(
                        f"Invalid last_verified date format '{lv}' in {rel} (use YYYY-MM-DD)."
                    )

    # 3. Generated docs freshness (regenerate into temp directory and diff)
    gen_dir = ROOT / "docs/generated"
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        expected_names = write_generated_docs(tmp_path)
        for name in expected_names:
            checked_in = gen_dir / name
            fresh = (tmp_path / name).read_text(encoding="utf-8")
            if not checked_in.exists():
                errors.append(
                    f"Missing generated doc docs/generated/{name}. Run `scripts/generate-docs` to create it."
                )
            elif checked_in.read_text(encoding="utf-8") != fresh:
                errors.append(
                    f"Stale generated doc docs/generated/{name}: never hand-edit docs/generated/. Run `scripts/generate-docs` to sync it with code."
                )

    # 4. Referenced repo file paths in system-of-record docs exist
    for folder_rel in ("docs/design-docs", "docs/architecture", "docs/golden-principles"):
        for md_file in sorted((ROOT / folder_rel).glob("*.md")):
            txt = md_file.read_text(encoding="utf-8")
            rel = md_file.relative_to(ROOT).as_posix()
            for code_path in CODE_PATH_RE.findall(txt):
                if "*" in code_path or "<" in code_path or "{" in code_path:
                    continue
                if not (ROOT / code_path).exists():
                    errors.append(
                        f"Dead code reference in {rel}: `{code_path}` does not exist in repository."
                    )

    # 5. Active exec plans must have a recent log/verified date (<= 14 days)
    for plan in sorted((ROOT / "docs/exec-plans/active").glob("*.md")):
        txt = plan.read_text(encoding="utf-8")
        rel = plan.relative_to(ROOT).as_posix()
        dates = []
        for d_str in DATE_RE.findall(txt):
            try:
                dates.append(datetime.strptime(d_str, "%Y-%m-%d").date())
            except ValueError:
                pass
        if not dates or (ref_today - max(dates)).days > 14:
            errors.append(
                f"Stale active exec plan {rel}: no progress date within the last 14 days. Update Progress Log or move to docs/exec-plans/completed/."
            )

    # 6. QUALITY_SCORE.md covers all layers & apps
    qs_path = ROOT / "docs/QUALITY_SCORE.md"
    if not qs_path.exists():
        errors.append("Missing docs/QUALITY_SCORE.md.")
    else:
        qs_txt = qs_path.read_text(encoding="utf-8")
        for required_tok in (
            "L0",
            "L1",
            "L2",
            "L3",
            "L4",
            "apps/core",
            "apps/game",
            "apps/lobby",
            "apps/spectate",
            "apps/replay",
            "apps/demo",
        ):
            if required_tok not in qs_txt:
                errors.append(
                    f"docs/QUALITY_SCORE.md is missing coverage row/token '{required_tok}'. Run scripts/gc/update_quality_score.py."
                )

    return errors, warnings


def main() -> int:
    errors, warnings = run_docs_checks()
    for w in warnings:
        print(f"WARN: {w}")
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        print(
            f"SUMMARY: [FAIL] docs-check found {len(errors)} error(s), {len(warnings)} warning(s)"
        )
        return 1
    print(f"SUMMARY: [PASS] docs-check clean (0 errors, {len(warnings)} warnings)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
