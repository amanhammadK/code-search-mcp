"""Tests for multi-language symbol indexing and file skeleton outlines."""

from __future__ import annotations

from pathlib import Path

from code_search_mcp.engine import CodeSearchEngine


def test_find_symbols_python_ast_spans_decorators_and_docstrings(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)
    res = engine.find_symbols(path="src/pkg/service.py")
    by_qname = {s.qualified_name: s for s in res.symbols}

    assert "Invoice" in by_qname
    assert by_qname["Invoice"].kind == "class"
    assert "@dataclass" in by_qname["Invoice"].decorators
    assert by_qname["Invoice"].docstring == "Represents a customer invoice."
    assert by_qname["Invoice"].end_line > by_qname["Invoice"].start_line

    assert "Invoice.dollars" in by_qname
    assert by_qname["Invoice.dollars"].kind == "method"
    assert "@property" in by_qname["Invoice.dollars"].decorators

    assert "Invoice.send_receipt" in by_qname
    assert "async def send_receipt" in by_qname["Invoice.send_receipt"].signature

    assert "compute_total" in by_qname
    assert by_qname["compute_total"].kind == "function"
    assert "-> int" in by_qname["compute_total"].signature


def test_find_symbols_typescript_go_and_rust(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)

    ts_res = engine.find_symbols(path="web/client.ts")
    ts_map = {(s.kind, s.qualified_name): s for s in ts_res.symbols}
    assert ("interface", "ClientConfig") in ts_map
    assert ("type", "RequestId") in ts_map
    assert ("enum", "HttpStatus") in ts_map
    assert ("class", "BillingClient") in ts_map
    assert ("method", "BillingClient.fetchInvoice") in ts_map
    assert ("function", "formatUsd") in ts_map
    assert ts_map[("class", "BillingClient")].docstring == "HTTP client for billing endpoints."

    go_res = engine.find_symbols(path="cmd/worker.go")
    go_map = {(s.kind, s.qualified_name): s for s in go_res.symbols}
    assert ("struct", "Worker") in go_map
    assert ("interface", "Runner") in go_map
    assert ("method", "Worker.Start") in go_map
    assert ("function", "NewWorker") in go_map
    assert go_map[("method", "Worker.Start")].docstring == "Start launches the worker loop."

    rs_res = engine.find_symbols(path="crates/engine.rs")
    rs_map = {(s.kind, s.qualified_name): s for s in rs_res.symbols}
    assert ("struct", "Indexer") in rs_map
    assert ("enum", "RankMode") in rs_map
    assert ("trait", "Scorer") in rs_map
    assert ("method", "Indexer::new") in rs_map
    assert ("method", "Indexer::refresh") in rs_map
    assert ("function", "normalize_term") in rs_map
    assert rs_map[("struct", "Indexer")].docstring == "Stores search index state."


def test_find_symbols_filters_and_handles_syntax_errors(sample_repo: Path) -> None:
    broken = sample_repo / "src" / "pkg" / "broken.py"
    broken.write_text("def incomplete(:\n    pass\n", encoding="utf-8")

    engine = CodeSearchEngine(sample_repo)
    res = engine.find_symbols(kind="method", query="receipt|Start|refresh")
    names = {s.qualified_name for s in res.symbols}
    assert names == {"Invoice.send_receipt", "Worker.Start", "Indexer::refresh"}
    assert any("broken.py" in err for err in res.parse_errors)


def test_get_outline_omits_bodies_for_python_ts_and_markdown(sample_repo: Path) -> None:
    engine = CodeSearchEngine(sample_repo)

    py_outline = engine.get_outline("src/pkg/service.py")
    assert py_outline.language == "python"
    assert "class Invoice:" in py_outline.outline
    assert "async def send_receipt(self, email: str) -> bool:" in py_outline.outline
    assert "tax = (subtotal * tax_bps)" not in py_outline.outline

    ts_outline = engine.get_outline("web/client.ts")
    assert ts_outline.language == "typescript"
    assert "BillingClient" in ts_outline.outline
    assert "return this.cfg.timeoutMs" not in ts_outline.outline

    md_outline = engine.get_outline("NOTES.md")
    assert md_outline.language == "markdown"
    assert "# Architecture" in md_outline.outline
    assert "## Indexing" in md_outline.outline
