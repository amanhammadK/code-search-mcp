"""Word-boundary identifier reference finder."""

from __future__ import annotations

import re

from code_search_mcp.ignore import walk_workspace_files
from code_search_mcp.models import Reference, ReferenceResult
from code_search_mcp.sandbox import BinaryFileError, FileTooLargeError, WorkspaceSandbox

DEFAULT_MAX_REFERENCES = 150
DEFAULT_MAX_LINE_LENGTH = 400

_IDENTIFIER_VALID_RE = re.compile(r"^[A-Za-z_$][\w$]*$")
_DEFINITION_HINT_RE = re.compile(
    r"^\s*(?:(?:export|default|pub(?:\([^)]*\))?|async|unsafe|const|static|abstract)\s+)*"
    r"(?:def|class|function|interface|struct|enum|trait|type|func)\b"
)
_IMPORT_HINT_RE = re.compile(r"^\s*(?:import|from|use|require)\b")


def _classify_role(line: str, identifier: str) -> str:
    stripped = line.strip()
    if _IMPORT_HINT_RE.match(stripped):
        return "import"
    if _DEFINITION_HINT_RE.match(stripped) and re.search(
        rf"\b(?:def|class|function|interface|struct|enum|trait|type|func)\s+(?:\([^)]*\)\s*)?{re.escape(identifier)}\b",
        stripped,
    ):
        return "definition"
    return "reference"


def find_references(
    sandbox: WorkspaceSandbox,
    identifier: str,
    *,
    path: str | None = None,
    glob: str | None = None,
    case_sensitive: bool = True,
    max_results: int = DEFAULT_MAX_REFERENCES,
    respect_gitignore: bool = True,
    include_hidden: bool = False,
) -> ReferenceResult:
    """Find all word-boundary occurrences of an identifier across the workspace."""
    ident = identifier.strip()
    if not ident or not _IDENTIFIER_VALID_RE.match(ident):
        raise ValueError(
            f"Invalid identifier {identifier!r}: expected a single programming identifier"
        )
    if max_results <= 0:
        raise ValueError("max_results must be positive")

    flags = 0 if case_sensitive else re.IGNORECASE
    # Use word-boundary anchors that also behave well with `$` identifiers in JS/TS.
    pattern = re.compile(rf"(?<![\w$]){re.escape(ident)}(?![\w$])", flags)

    refs: list[Reference] = []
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
        rel_path = sandbox.to_relative_posix(file_path)
        file_hits = 0

        for idx, line in enumerate(text.splitlines()):
            for match in pattern.finditer(line):
                if len(refs) >= max_results:
                    truncated = True
                    break
                display_line = (
                    line
                    if len(line) <= DEFAULT_MAX_LINE_LENGTH
                    else line[: DEFAULT_MAX_LINE_LENGTH - 3] + "..."
                )
                refs.append(
                    Reference(
                        path=rel_path,
                        line_number=idx + 1,
                        column=match.start() + 1,
                        end_column=match.end() + 1,
                        line=display_line,
                        role=_classify_role(line, ident),
                    )
                )
                file_hits += 1
            if truncated:
                break

        if file_hits > 0:
            files_matched += 1
        if truncated:
            break

    return ReferenceResult(
        identifier=ident,
        references=tuple(refs),
        files_searched=files_searched,
        files_matched=files_matched,
        truncated=truncated,
    )
