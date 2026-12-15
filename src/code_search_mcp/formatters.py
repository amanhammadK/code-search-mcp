"""Compact text and JSON formatters for CLI and MCP tool responses."""

from __future__ import annotations

import json
from typing import Any

from code_search_mcp.models import (
    FileSlice,
    OutlineResult,
    ReferenceResult,
    SearchResult,
    SymbolResult,
)


def to_json(payload: dict[str, Any], *, indent: int | None = 2) -> str:
    """Serialize structured payloads to deterministic UTF-8 JSON."""
    return json.dumps(payload, indent=indent, ensure_ascii=False)


def format_search_result(result: SearchResult) -> str:
    """Render a compact ripgrep-like text summary of search matches."""
    if not result.matches:
        return f"No matches for {result.pattern!r} ({result.files_searched} files searched)."

    lines: list[str] = []
    for match in result.matches:
        for ctx in match.before:
            lines.append(f"{match.path}-{ctx.line_number}- {ctx.text}")
        lines.append(f"{match.path}:{match.line_number}:{match.column}: {match.line}")
        for ctx in match.after:
            lines.append(f"{match.path}-{ctx.line_number}- {ctx.text}")
        if match.before or match.after:
            lines.append("--")

    if lines and lines[-1] == "--":
        lines.pop()

    summary = (
        f"\n{len(result.matches)} match(es) across {result.files_matched}/"
        f"{result.files_searched} file(s)"
    )
    if result.truncated:
        summary += " [truncated]"
    lines.append(summary)
    return "\n".join(lines)


def format_symbol_result(result: SymbolResult, *, include_docstrings: bool = True) -> str:
    """Render symbols in a compact, grep-friendly tabular format."""
    if not result.symbols:
        msg = f"No symbols found ({result.files_indexed} files indexed)."
        if result.parse_errors:
            msg += "\nParse errors:\n" + "\n".join(f"  - {e}" for e in result.parse_errors)
        return msg

    lines: list[str] = []
    for sym in result.symbols:
        header = (
            f"{sym.path}:{sym.start_line}-{sym.end_line} "
            f"[{sym.kind}] {sym.qualified_name} :: {sym.signature}"
        )
        lines.append(header)
        if include_docstrings and sym.docstring:
            first_line = sym.docstring.splitlines()[0].strip()
            lines.append(f"    doc: {first_line}")

    summary = f"\n{len(result.symbols)} symbol(s) across {result.files_indexed} file(s)"
    if result.truncated:
        summary += " [truncated]"
    lines.append(summary)
    if result.parse_errors:
        lines.append("Parse errors:")
        for err in result.parse_errors:
            lines.append(f"  - {err}")
    return "\n".join(lines)


def format_outline_result(result: OutlineResult) -> str:
    """Render a file outline."""
    return result.outline


def format_reference_result(result: ReferenceResult) -> str:
    """Render identifier references with line/column coordinates and role hints."""
    if not result.references:
        return (
            f"No references found for {result.identifier!r} "
            f"({result.files_searched} files searched)."
        )

    lines: list[str] = []
    for ref in result.references:
        lines.append(f"{ref.path}:{ref.line_number}:{ref.column} [{ref.role}] {ref.line}")

    summary = (
        f"\n{len(result.references)} reference(s) across {result.files_matched}/"
        f"{result.files_searched} file(s)"
    )
    if result.truncated:
        summary += " [truncated]"
    lines.append(summary)
    return "\n".join(lines)


def format_file_slice(result: FileSlice, *, line_numbers: bool = True) -> str:
    """Render an exact line range with optional right-aligned line numbers."""
    header = (
        f"# {result.path} (lines {result.start_line}-{result.end_line} of {result.total_lines})"
    )
    if not result.lines:
        return header + "\n(empty range)"

    width = len(str(result.end_line))
    body: list[str] = [header]
    for offset, line in enumerate(result.lines):
        if line_numbers:
            body.append(f"{result.start_line + offset:>{width}} | {line}")
        else:
            body.append(line)

    if result.truncated and result.next_start_line is not None:
        body.append(
            f"# [truncated at line {result.end_line}; call read_slice with "
            f"start_line={result.next_start_line} to continue]"
        )
    return "\n".join(body)
