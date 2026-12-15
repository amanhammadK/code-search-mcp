"""Data models for search, symbol indexing, outlines, references, and file slices."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ContextLine:
    """A single context line surrounding a search match."""

    line_number: int
    text: str


@dataclass(frozen=True)
class SearchMatch:
    """A single text or regex match within a file."""

    path: str
    line_number: int
    column: int
    end_column: int
    match_text: str
    line: str
    before: tuple[ContextLine, ...] = ()
    after: tuple[ContextLine, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "line_number": self.line_number,
            "column": self.column,
            "end_column": self.end_column,
            "match_text": self.match_text,
            "line": self.line,
            "before": [asdict(item) for item in self.before],
            "after": [asdict(item) for item in self.after],
        }


@dataclass(frozen=True)
class SearchResult:
    """Bounded text search result across a workspace."""

    pattern: str
    matches: tuple[SearchMatch, ...]
    files_searched: int
    files_matched: int
    truncated: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "pattern": self.pattern,
            "total_matches": len(self.matches),
            "files_searched": self.files_searched,
            "files_matched": self.files_matched,
            "truncated": self.truncated,
            "matches": [m.to_dict() for m in self.matches],
        }


@dataclass(frozen=True)
class Symbol:
    """A code symbol extracted via AST or language-specific parser."""

    name: str
    qualified_name: str
    kind: str
    language: str
    path: str
    start_line: int
    end_line: int
    signature: str
    parent: str | None = None
    docstring: str | None = None
    decorators: tuple[str, ...] = ()

    def to_dict(self, include_docstring: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "qualified_name": self.qualified_name,
            "kind": self.kind,
            "language": self.language,
            "path": self.path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "signature": self.signature,
        }
        if self.parent is not None:
            payload["parent"] = self.parent
        if self.decorators:
            payload["decorators"] = list(self.decorators)
        if include_docstring and self.docstring is not None:
            payload["docstring"] = self.docstring
        return payload


@dataclass(frozen=True)
class SymbolResult:
    """Bounded result from symbol lookup across files."""

    symbols: tuple[Symbol, ...]
    files_indexed: int
    parse_errors: tuple[str, ...] = ()
    truncated: bool = False

    def to_dict(self, include_docstrings: bool = True) -> dict[str, Any]:
        return {
            "total_symbols": len(self.symbols),
            "files_indexed": self.files_indexed,
            "truncated": self.truncated,
            "parse_errors": list(self.parse_errors),
            "symbols": [s.to_dict(include_docstring=include_docstrings) for s in self.symbols],
        }


@dataclass(frozen=True)
class OutlineResult:
    """Skeleton outline of a single source file without implementation bodies."""

    path: str
    language: str
    total_lines: int
    symbols: tuple[Symbol, ...]
    outline: str
    parse_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "path": self.path,
            "language": self.language,
            "total_lines": self.total_lines,
            "symbol_count": len(self.symbols),
            "outline": self.outline,
            "symbols": [s.to_dict() for s in self.symbols],
        }
        if self.parse_error is not None:
            payload["parse_error"] = self.parse_error
        return payload


@dataclass(frozen=True)
class Reference:
    """A single word-boundary usage of an identifier."""

    path: str
    line_number: int
    column: int
    end_column: int
    line: str
    role: str = "reference"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ReferenceResult:
    """Bounded identifier reference search result."""

    identifier: str
    references: tuple[Reference, ...]
    files_searched: int
    files_matched: int
    truncated: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "identifier": self.identifier,
            "total_references": len(self.references),
            "files_searched": self.files_searched,
            "files_matched": self.files_matched,
            "truncated": self.truncated,
            "references": [r.to_dict() for r in self.references],
        }


@dataclass(frozen=True)
class FileSlice:
    """Exact line-range slice read from a workspace file."""

    path: str
    start_line: int
    end_line: int
    total_lines: int
    lines: tuple[str, ...]
    truncated: bool = False
    next_start_line: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "path": self.path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "total_lines": self.total_lines,
            "line_count": len(self.lines),
            "truncated": self.truncated,
            "content": "\n".join(self.lines),
        }
        if self.next_start_line is not None:
            payload["next_start_line"] = self.next_start_line
        return payload
