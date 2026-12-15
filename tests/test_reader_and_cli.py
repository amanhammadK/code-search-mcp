"""Tests for read_slice and CLI subcommands/exit codes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from code_search_mcp.cli import main
from code_search_mcp.engine import CodeSearchEngine


def test_read_slice_exact_range_and_truncation(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)
    sl = engine.read_slice("src/pkg/service.py", start_line=6, end_line=10)
    assert sl.start_line == 6
    assert sl.end_line == 10
    assert len(sl.lines) == 5
    assert sl.lines[0] == "@dataclass"
    assert not sl.truncated

    # max_lines caps large slice and reports next_start_line
    capped = engine.read_slice("src/pkg/service.py", start_line=1, end_line=25, max_lines=5)
    assert capped.start_line == 1
    assert capped.end_line == 5
    assert capped.truncated is True
    assert capped.next_start_line == 6

    # Empty file handled cleanly
    empty = sample_repo / "empty.txt"
    empty.write_text("", encoding="utf-8")
    empty_slice = engine.read_slice("empty.txt", start_line=1, end_line=10)
    assert empty_slice.total_lines == 0
    assert empty_slice.lines == ()


def test_read_slice_validates_bounds(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)
    with pytest.raises(ValueError, match="start_line"):
        engine.read_slice("src/pkg/service.py", start_line=0)
    with pytest.raises(ValueError, match="end_line"):
        engine.read_slice("src/pkg/service.py", start_line=10, end_line=5)


def test_cli_subcommands_json_and_text_outputs(
    sample_repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = str(sample_repo)

    rc = main(["search", "compute_total", "--root", root, "--glob", "*.py", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["total_matches"] >= 3

    rc = main(["symbols", "--root", root, "--kind", "class", "--json"])
    assert rc == 0
    sym_payload = json.loads(capsys.readouterr().out)
    sym_names = {s["name"] for s in sym_payload["symbols"]}
    assert {"Invoice", "BillingClient"}.issubset(sym_names)

    rc = main(["outline", "src/pkg/service.py", "--root", root])
    assert rc == 0
    outline_out = capsys.readouterr().out
    assert "class Invoice:" in outline_out

    rc = main(["refs", "compute_total", "--root", root, "--json"])
    assert rc == 0
    refs_payload = json.loads(capsys.readouterr().out)
    assert refs_payload["total_references"] == 4

    rc = main(["read", "src/pkg/service.py", "--root", root, "--start", "1", "--end", "3"])
    assert rc == 0
    read_out = capsys.readouterr().out
    assert "Core billing service module" in read_out


def test_cli_error_exit_codes(sample_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = str(sample_repo)

    # Path traversal -> exit code 1
    rc = main(["read", "../escape.txt", "--root", root])
    assert rc == 1
    assert "escapes workspace root" in capsys.readouterr().err

    # Invalid regex -> exit code 2
    rc = main(["search", "(broken", "--root", root])
    assert rc == 2
    assert "Invalid regular expression" in capsys.readouterr().err
