"""Unified facade for sandboxed codebase search, symbol indexing, and slicing."""

from __future__ import annotations

import os

from code_search_mcp.models import (
    FileSlice,
    OutlineResult,
    ReferenceResult,
    SearchResult,
    SymbolResult,
)
from code_search_mcp.outline import get_outline
from code_search_mcp.reader import DEFAULT_MAX_SLICE_LINES, read_slice
from code_search_mcp.references import DEFAULT_MAX_REFERENCES, find_references
from code_search_mcp.sandbox import DEFAULT_MAX_FILE_BYTES, WorkspaceSandbox
from code_search_mcp.search import (
    DEFAULT_MAX_LINE_LENGTH,
    DEFAULT_MAX_MATCHES,
    DEFAULT_MAX_MATCHES_PER_FILE,
    search_text,
)
from code_search_mcp.symbols import DEFAULT_MAX_SYMBOLS, find_symbols


class CodeSearchEngine:
    """High-level interface binding a workspace sandbox to all code navigation tools."""

    def __init__(
        self,
        root: str | os.PathLike[str],
        *,
        max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
        respect_gitignore: bool = True,
    ) -> None:
        self.sandbox = WorkspaceSandbox(root, max_file_bytes=max_file_bytes)
        self.default_respect_gitignore = respect_gitignore

    def search_text(
        self,
        pattern: str,
        *,
        path: str | None = None,
        glob: str | None = None,
        case_sensitive: bool = True,
        literal: bool = False,
        context_lines: int = 0,
        max_matches: int = DEFAULT_MAX_MATCHES,
        max_matches_per_file: int = DEFAULT_MAX_MATCHES_PER_FILE,
        max_line_length: int = DEFAULT_MAX_LINE_LENGTH,
        respect_gitignore: bool | None = None,
        include_hidden: bool = False,
    ) -> SearchResult:
        return search_text(
            self.sandbox,
            pattern,
            path=path,
            glob=glob,
            case_sensitive=case_sensitive,
            literal=literal,
            context_lines=context_lines,
            max_matches=max_matches,
            max_matches_per_file=max_matches_per_file,
            max_line_length=max_line_length,
            respect_gitignore=(
                self.default_respect_gitignore if respect_gitignore is None else respect_gitignore
            ),
            include_hidden=include_hidden,
        )

    def find_symbols(
        self,
        *,
        query: str | None = None,
        kind: str | None = None,
        path: str | None = None,
        glob: str | None = None,
        max_results: int = DEFAULT_MAX_SYMBOLS,
        respect_gitignore: bool | None = None,
        include_hidden: bool = False,
    ) -> SymbolResult:
        return find_symbols(
            self.sandbox,
            query=query,
            kind=kind,
            path=path,
            glob=glob,
            max_results=max_results,
            respect_gitignore=(
                self.default_respect_gitignore if respect_gitignore is None else respect_gitignore
            ),
            include_hidden=include_hidden,
        )

    def get_outline(
        self,
        path: str,
        *,
        include_docstrings: bool = True,
    ) -> OutlineResult:
        return get_outline(
            self.sandbox,
            path,
            include_docstrings=include_docstrings,
        )

    def find_references(
        self,
        identifier: str,
        *,
        path: str | None = None,
        glob: str | None = None,
        case_sensitive: bool = True,
        max_results: int = DEFAULT_MAX_REFERENCES,
        respect_gitignore: bool | None = None,
        include_hidden: bool = False,
    ) -> ReferenceResult:
        return find_references(
            self.sandbox,
            identifier,
            path=path,
            glob=glob,
            case_sensitive=case_sensitive,
            max_results=max_results,
            respect_gitignore=(
                self.default_respect_gitignore if respect_gitignore is None else respect_gitignore
            ),
            include_hidden=include_hidden,
        )

    def read_slice(
        self,
        path: str,
        *,
        start_line: int = 1,
        end_line: int | None = None,
        max_lines: int = DEFAULT_MAX_SLICE_LINES,
    ) -> FileSlice:
        return read_slice(
            self.sandbox,
            path,
            start_line=start_line,
            end_line=end_line,
            max_lines=max_lines,
        )
