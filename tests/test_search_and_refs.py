"""Tests for ripgrep-style text search and word-boundary reference lookup."""

from __future__ import annotations

from pathlib import Path

import pytest

from code_search_mcp.engine import CodeSearchEngine


def test_search_text_regex_glob_and_context_lines(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)
    res = engine.search_text(
        r"def\s+compute_total\(",
        glob="*.py",
        context_lines=1,
    )
    assert len(res.matches) == 1
    match = res.matches[0]
    assert match.path == "src/pkg/service.py"
    assert match.match_text == "def compute_total("
    assert len(match.after) == 1
    assert "Compute final total" in match.after[0].text
    assert not res.truncated


def test_search_text_literal_and_case_insensitive(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)
    # Literal mode treats regex metacharacters as plain text
    res = engine.search_text("amount_cents / 100.0", literal=True)
    assert len(res.matches) == 1
    assert res.matches[0].path == "src/pkg/service.py"

    # Case-insensitive search matches INVOICE across Python and TypeScript
    ci = engine.search_text("invoice", case_sensitive=False, glob="web/*.ts")
    assert len(ci.matches) >= 2
    assert all(m.path == "web/client.ts" for m in ci.matches)


def test_search_text_respects_gitignore_and_truncates(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)
    # secret_token appears in app.log (ignored), dist/bundle.js (ignored), and important.log (negated)
    res = engine.search_text("secret_token")
    assert [m.path for m in res.matches] == ["important.log"]

    # Truncation limit works cleanly
    bounded = engine.search_text("e", max_matches=3, max_matches_per_file=2)
    assert len(bounded.matches) == 3
    assert bounded.truncated is True


def test_search_text_rejects_invalid_regex_and_bad_context(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)
    with pytest.raises(ValueError, match="Invalid regular expression"):
        engine.search_text("[unclosed")
    with pytest.raises(ValueError, match="context_lines"):
        engine.search_text("foo", context_lines=99)


def test_find_references_enforces_word_boundaries_and_roles(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)
    res = engine.find_references("compute_total", glob="*.py")

    # Must NOT match `compute_total_legacy`
    assert all("compute_total_legacy" not in ref.line for ref in res.references)
    roles = {ref.role for ref in res.references}
    assert "definition" in roles
    assert "import" in roles
    assert "reference" in roles
    assert len(res.references) == 4


def test_find_references_rejects_invalid_identifier(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)
    with pytest.raises(ValueError, match="Invalid identifier"):
        engine.find_references("not valid!")
    with pytest.raises(ValueError, match="Invalid identifier"):
        engine.find_references("   ")
