"""Exact line-range file reader with workspace sandboxing and bounded slices."""

from __future__ import annotations

from code_search_mcp.models import FileSlice
from code_search_mcp.sandbox import WorkspaceSandbox

DEFAULT_MAX_SLICE_LINES = 400
HARD_MAX_SLICE_LINES = 2000


def read_slice(
    sandbox: WorkspaceSandbox,
    path: str,
    *,
    start_line: int = 1,
    end_line: int | None = None,
    max_lines: int = DEFAULT_MAX_SLICE_LINES,
) -> FileSlice:
    """Read an exact 1-indexed inclusive line range from an in-workspace text file."""
    if start_line < 1:
        raise ValueError("start_line must be >= 1")
    if max_lines < 1 or max_lines > HARD_MAX_SLICE_LINES:
        raise ValueError(f"max_lines must be between 1 and {HARD_MAX_SLICE_LINES}")
    if end_line is not None and end_line < start_line:
        raise ValueError("end_line must be >= start_line")

    resolved = sandbox.resolve_path(path, must_exist=True, allow_dir=False)
    rel_path = sandbox.to_relative_posix(resolved)
    text = sandbox.read_text(resolved)
    all_lines = text.splitlines()
    total_lines = len(all_lines)

    if total_lines == 0:
        return FileSlice(
            path=rel_path,
            start_line=1,
            end_line=0,
            total_lines=0,
            lines=(),
            truncated=False,
            next_start_line=None,
        )

    if start_line > total_lines:
        return FileSlice(
            path=rel_path,
            start_line=start_line,
            end_line=total_lines,
            total_lines=total_lines,
            lines=(),
            truncated=False,
            next_start_line=None,
        )

    requested_end = total_lines if end_line is None else min(end_line, total_lines)
    capped_end = min(requested_end, start_line + max_lines - 1)
    truncated = capped_end < requested_end
    next_start = capped_end + 1 if truncated else None

    sliced = tuple(all_lines[start_line - 1 : capped_end])
    return FileSlice(
        path=rel_path,
        start_line=start_line,
        end_line=capped_end,
        total_lines=total_lines,
        lines=sliced,
        truncated=truncated,
        next_start_line=next_start,
    )
