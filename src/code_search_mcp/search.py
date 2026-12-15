"""Ripgrep-style text and regex search engine with bounded context lines."""

from __future__ import annotations

import re

from code_search_mcp.ignore import walk_workspace_files
from code_search_mcp.models import ContextLine, SearchMatch, SearchResult
from code_search_mcp.sandbox import BinaryFileError, FileTooLargeError, WorkspaceSandbox

MAX_CONTEXT_LINES = 20
DEFAULT_MAX_MATCHES = 100
DEFAULT_MAX_MATCHES_PER_FILE = 25
DEFAULT_MAX_LINE_LENGTH = 400


def _truncate_line(text: str, max_length: int) -> str:
    if len(text) <= max_length:
        return text
    return text[: max_length - 3] + "..."


def search_text(
    sandbox: WorkspaceSandbox,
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
    respect_gitignore: bool = True,
    include_hidden: bool = False,
) -> SearchResult:
    """Search files under the sandbox root for regex or literal matches."""
    if not pattern:
        raise ValueError("Search pattern must not be empty")
    if context_lines < 0 or context_lines > MAX_CONTEXT_LINES:
        raise ValueError(f"context_lines must be between 0 and {MAX_CONTEXT_LINES}")
    if max_matches <= 0:
        raise ValueError("max_matches must be positive")
    if max_matches_per_file <= 0:
        raise ValueError("max_matches_per_file must be positive")
    if max_line_length < 20:
        raise ValueError("max_line_length must be at least 20")

    flags = 0 if case_sensitive else re.IGNORECASE
    regex_source = re.escape(pattern) if literal else pattern
    try:
        compiled = re.compile(regex_source, flags)
    except re.error as exc:
        raise ValueError(f"Invalid regular expression {pattern!r}: {exc}") from exc

    matches: list[SearchMatch] = []
    files_searched = 0
    files_matched = 0
    truncated = False

    for file_path in walk_workspace_files(
        sandbox,
        path=path,
        glob=glob,
        respect_gitignore=respect_gitignore,
        include_hidden=include_hidden,
    ):
        try:
            text = sandbox.read_text(file_path)
        except (BinaryFileError, FileTooLargeError, OSError):
            continue

        files_searched += 1
        lines = text.splitlines()
        rel_path = sandbox.to_relative_posix(file_path)
        file_hits = 0

        for idx, line in enumerate(lines):
            found = compiled.search(line)
            if found is None:
                continue

            if file_hits >= max_matches_per_file:
                truncated = True
                break
            if len(matches) >= max_matches:
                truncated = True
                break

            before: list[ContextLine] = []
            after: list[ContextLine] = []
            if context_lines > 0:
                start_before = max(0, idx - context_lines)
                for b_idx in range(start_before, idx):
                    before.append(
                        ContextLine(
                            line_number=b_idx + 1,
                            text=_truncate_line(lines[b_idx], max_line_length),
                        )
                    )
                end_after = min(len(lines), idx + 1 + context_lines)
                for a_idx in range(idx + 1, end_after):
                    after.append(
                        ContextLine(
                            line_number=a_idx + 1,
                            text=_truncate_line(lines[a_idx], max_line_length),
                        )
                    )

            matches.append(
                SearchMatch(
                    path=rel_path,
                    line_number=idx + 1,
                    column=found.start() + 1,
                    end_column=found.end() + 1,
                    match_text=found.group(0),
                    line=_truncate_line(line, max_line_length),
                    before=tuple(before),
                    after=tuple(after),
                )
            )
            file_hits += 1

        if file_hits > 0:
            files_matched += 1
        if len(matches) >= max_matches and truncated:
            break

    return SearchResult(
        pattern=pattern,
        matches=tuple(matches),
        files_searched=files_searched,
        files_matched=files_matched,
        truncated=truncated,
    )
