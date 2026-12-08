"""Phase 3 tests exercising the knowledge-base linter and doc-check contracts."""

from __future__ import annotations

from scripts.docs_check import run_docs_checks


def test_knowledge_base_docs_check_clean() -> None:
    """All AGENTS/ARCHITECTURE limits, links, front-matter, exec plans, and generated docs stay clean."""
    errors, _warnings = run_docs_checks()
    assert not errors, "\n".join(errors)
