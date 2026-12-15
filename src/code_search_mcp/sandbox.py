"""Workspace root sandboxing, path validation, and safe text reading."""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_MAX_FILE_BYTES = 2 * 1024 * 1024  # 2 MiB
_BINARY_SNIFF_BYTES = 8192


class SandboxError(ValueError):
    """Raised when a path escapes or violates the configured workspace root."""


class BinaryFileError(ValueError):
    """Raised when a text operation targets a binary file."""


class FileTooLargeError(ValueError):
    """Raised when a target file exceeds the configured byte limit."""


def is_binary_bytes(sample: bytes) -> bool:
    """Return True if a byte sample looks like a binary (non-text) file."""
    if not sample:
        return False
    if b"\x00" in sample:
        return True
    # Check for UTF-16 BOMs which may contain NUL bytes (already caught above if present)
    # Count non-text control characters (excluding tab, LF, CR, FF, VT, ESC).
    text_controls = {7, 8, 9, 10, 11, 12, 13, 27}
    non_text = sum(1 for b in sample if b < 32 and b not in text_controls)
    return (non_text / len(sample)) > 0.30


class WorkspaceSandbox:
    """Enforces strict containment of all file operations within a workspace root."""

    def __init__(
        self,
        root: str | os.PathLike[str],
        *,
        max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    ) -> None:
        root_path = Path(root)
        if not root_path.exists():
            raise SandboxError(f"Workspace root does not exist: {root}")
        if not root_path.is_dir():
            raise SandboxError(f"Workspace root is not a directory: {root}")
        if max_file_bytes <= 0:
            raise ValueError("max_file_bytes must be positive")
        self._root = root_path.resolve(strict=True)
        self._max_file_bytes = max_file_bytes

    @property
    def root(self) -> Path:
        """Resolved canonical workspace root directory."""
        return self._root

    @property
    def max_file_bytes(self) -> int:
        """Maximum allowed file size in bytes for text operations."""
        return self._max_file_bytes

    def is_within_root(self, candidate: Path) -> bool:
        """Return True if candidate resolves inside the workspace root."""
        try:
            resolved = candidate.resolve(strict=False)
            resolved.relative_to(self._root)
            return True
        except (OSError, ValueError):
            return False

    def resolve_path(
        self,
        raw_path: str | os.PathLike[str],
        *,
        must_exist: bool = True,
        allow_dir: bool = False,
    ) -> Path:
        """Resolve a user-supplied path and guarantee it stays within the workspace root.

        Blocks `..` traversal, external absolute paths, and symlinks pointing outside root.
        """
        path_str = os.fspath(raw_path)
        if "\x00" in path_str:
            raise SandboxError("Path contains NUL byte")

        candidate = Path(path_str)
        joined = candidate if candidate.is_absolute() else self._root / candidate

        # Always check lexical/non-strict containment before touching filesystem existence
        # to avoid leaking whether external paths exist.
        try:
            preliminary = joined.resolve(strict=False)
        except OSError as exc:
            raise SandboxError(f"Unable to resolve path {path_str!r}: {exc}") from exc

        try:
            preliminary.relative_to(self._root)
        except ValueError as exc:
            raise SandboxError(f"Access denied: path {path_str!r} escapes workspace root") from exc

        if must_exist:
            try:
                resolved = joined.resolve(strict=True)
            except FileNotFoundError as exc:
                raise FileNotFoundError(f"Path not found in workspace: {path_str}") from exc
            except OSError as exc:
                raise SandboxError(f"Unable to resolve path {path_str!r}: {exc}") from exc

            try:
                resolved.relative_to(self._root)
            except ValueError as exc:
                raise SandboxError(
                    f"Access denied: path {path_str!r} escapes workspace root"
                ) from exc

            if not allow_dir and resolved.is_dir():
                raise SandboxError(f"Expected a file, but got a directory: {path_str}")
            return resolved

        return preliminary

    def to_relative_posix(self, path: Path) -> str:
        """Convert an in-workspace path to a normalized POSIX relative path string."""
        resolved = path.resolve(strict=False)
        try:
            rel = resolved.relative_to(self._root)
        except ValueError as exc:
            raise SandboxError(f"Path {str(path)!r} is outside workspace root") from exc
        return rel.as_posix()

    def is_binary_file(self, path: Path) -> bool:
        """Check whether an in-workspace file is binary."""
        with path.open("rb") as handle:
            sample = handle.read(_BINARY_SNIFF_BYTES)
        return is_binary_bytes(sample)

    def read_text(self, path: Path, *, max_bytes: int | None = None) -> str:
        """Read a UTF-8 (with fallback) text file safely after enforcing size and binary checks."""
        resolved = self.resolve_path(path, must_exist=True, allow_dir=False)
        limit = self._max_file_bytes if max_bytes is None else max_bytes
        size = resolved.stat().st_size
        if size > limit:
            rel = self.to_relative_posix(resolved)
            raise FileTooLargeError(
                f"File {rel!r} is {size} bytes, exceeding limit of {limit} bytes"
            )

        with resolved.open("rb") as handle:
            raw = handle.read()

        if is_binary_bytes(raw[:_BINARY_SNIFF_BYTES]):
            rel = self.to_relative_posix(resolved)
            raise BinaryFileError(f"Refusing to read binary file: {rel}")

        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("utf-8", errors="replace")
