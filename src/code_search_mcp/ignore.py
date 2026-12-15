"""Gitignore-aware workspace file traversal and glob filtering."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from code_search_mcp.sandbox import WorkspaceSandbox

ALWAYS_SKIP_DIRS = frozenset({".git"})
DEFAULT_SKIP_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "node_modules",
        ".venv",
        "venv",
    }
)


def _glob_to_regex(pattern: str) -> str:
    """Translate a gitignore/fnmatch-style glob fragment (with **) into regex."""
    out: list[str] = []
    i = 0
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                # Consume consecutive stars
                while i + 1 < n and pattern[i + 1] == "*":
                    i += 1
                if i + 1 < n and pattern[i + 1] == "/":
                    out.append("(?:.*/)?")
                    i += 2
                    continue
                out.append(".*")
            else:
                out.append("[^/]*")
        elif ch == "?":
            out.append("[^/]")
        elif ch == "[":
            j = i + 1
            if j < n and pattern[j] in ("!", "^"):
                j += 1
            if j < n and pattern[j] == "]":
                j += 1
            while j < n and pattern[j] != "]":
                j += 1
            if j >= n:
                out.append(r"\[")
            else:
                content = pattern[i + 1 : j]
                if content and content[0] == "!":
                    content = "^" + content[1:]
                out.append(f"[{content}]")
                i = j
        else:
            out.append(re.escape(ch))
        i += 1
    return "".join(out)


def compile_path_glob(pattern: str) -> re.Pattern[str]:
    """Compile a user-facing file glob (e.g. '*.py', 'src/**/*.ts', 'tests/test_*.py')."""
    normalized = pattern.strip().replace("\\", "/")
    if normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized.startswith("/"):
        normalized = normalized[1:]
        regex = "^" + _glob_to_regex(normalized) + "$"
    elif "/" in normalized:
        regex = "^" + _glob_to_regex(normalized) + "$"
    else:
        # Match basename anywhere in tree
        regex = "(?:^|/)" + _glob_to_regex(normalized) + "$"
    return re.compile(regex)


@dataclass(frozen=True)
class _IgnoreRule:
    """A single compiled rule from a .gitignore file."""

    base_rel: str
    pattern: re.Pattern[str]
    negated: bool
    dir_only: bool
    basename_only: bool

    def matches(self, rel_posix: str, is_dir: bool) -> bool:
        if self.dir_only and not is_dir:
            return False

        if self.base_rel:
            prefix = self.base_rel + "/"
            if not rel_posix.startswith(prefix):
                return False
            sub_path = rel_posix[len(prefix) :]
        else:
            sub_path = rel_posix

        if self.basename_only:
            target = sub_path.rsplit("/", 1)[-1]
            return self.pattern.match(target) is not None
        return self.pattern.match(sub_path) is not None


def _parse_gitignore_lines(lines: list[str], base_rel: str) -> list[_IgnoreRule]:
    """Parse lines from a .gitignore file scoped to `base_rel`."""
    rules: list[_IgnoreRule] = []
    for raw_line in lines:
        line = raw_line.rstrip("\r\n")
        if not line or line.startswith("#"):
            continue
        # Strip trailing unescaped spaces
        while line.endswith(" ") and not line.endswith("\\ "):
            line = line[:-1]
        if not line:
            continue

        negated = False
        if line.startswith("!"):
            negated = True
            line = line[1:]
        elif line.startswith(r"\#") or line.startswith(r"\!"):
            line = line[1:]

        if not line:
            continue

        dir_only = line.endswith("/")
        if dir_only:
            line = line[:-1]
        if not line:
            continue

        anchored = line.startswith("/")
        if anchored:
            line = line[1:]

        has_slash = "/" in line
        basename_only = not anchored and not has_slash

        if basename_only:
            regex_str = "^" + _glob_to_regex(line) + "$"
        else:
            regex_str = "^" + _glob_to_regex(line) + "$"

        rules.append(
            _IgnoreRule(
                base_rel=base_rel,
                pattern=re.compile(regex_str),
                negated=negated,
                dir_only=dir_only,
                basename_only=basename_only,
            )
        )
    return rules


class GitIgnoreMatcher:
    """Evaluates nested .gitignore files in order from root to subdirectories."""

    def __init__(self) -> None:
        self._rules: list[_IgnoreRule] = []

    def add_file(self, ignore_file: Path, base_rel: str) -> None:
        """Load rules from a .gitignore file if it exists and is readable."""
        if not ignore_file.is_file():
            return
        try:
            content = ignore_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        self._rules.extend(_parse_gitignore_lines(content.splitlines(), base_rel))

    def is_ignored(self, rel_posix: str, *, is_dir: bool) -> bool:
        """Return True if the path is ignored by accumulated gitignore rules."""
        ignored = False
        for rule in self._rules:
            if rule.matches(rel_posix, is_dir):
                ignored = not rule.negated
        return ignored


def walk_workspace_files(
    sandbox: WorkspaceSandbox,
    *,
    path: str | None = None,
    glob: str | None = None,
    respect_gitignore: bool = True,
    include_hidden: bool = False,
) -> Iterator[Path]:
    """Yield in-workspace files sorted deterministically, honoring sandbox & .gitignore.

    Symlinks resolving outside the workspace root are silently skipped during traversal.
    """
    glob_re = compile_path_glob(glob) if glob else None

    if path:
        target = sandbox.resolve_path(path, must_exist=True, allow_dir=True)
        if target.is_file():
            rel = sandbox.to_relative_posix(target)
            if glob_re is None or glob_re.search(rel):
                yield target
            return
        start_dir = target
    else:
        start_dir = sandbox.root

    matcher = GitIgnoreMatcher()
    if respect_gitignore:
        # Load root .gitignore and any intermediate .gitignore files up to start_dir.
        root_gitignore = sandbox.root / ".gitignore"
        matcher.add_file(root_gitignore, "")
        if start_dir != sandbox.root:
            rel_parts = start_dir.relative_to(sandbox.root).parts
            curr = sandbox.root
            for part in rel_parts[:-1]:
                curr = curr / part
                base_rel = sandbox.to_relative_posix(curr)
                matcher.add_file(curr / ".gitignore", base_rel)

    # Walk manually using an explicit stack so nested .gitignore rules stay cleanly scoped.
    def _walk(directory: Path, active_rules: list[_IgnoreRule]) -> Iterator[Path]:
        dir_rel = "" if directory == sandbox.root else sandbox.to_relative_posix(directory)
        current_rules = list(active_rules)

        if respect_gitignore and directory != sandbox.root:
            nested = directory / ".gitignore"
            if nested.is_file() and sandbox.is_within_root(nested):
                try:
                    lines = nested.read_text(encoding="utf-8", errors="replace").splitlines()
                    current_rules.extend(_parse_gitignore_lines(lines, dir_rel))
                except OSError:
                    pass

        try:
            entries = sorted(os.scandir(directory), key=lambda e: e.name)
        except OSError:
            return

        subdirs: list[Path] = []
        for entry in entries:
            name = entry.name
            if name in ALWAYS_SKIP_DIRS:
                continue

            entry_path = Path(entry.path)
            if not sandbox.is_within_root(entry_path):
                continue

            try:
                is_dir = entry.is_dir(follow_symlinks=True)
            except OSError:
                continue

            if is_dir and respect_gitignore and name in DEFAULT_SKIP_DIRS:
                continue

            if not include_hidden and name.startswith(".") and name != ".gitignore" and is_dir:
                continue

            rel_posix = f"{dir_rel}/{name}" if dir_rel else name

            if respect_gitignore and _eval_rules(current_rules, rel_posix, is_dir=is_dir):
                continue

            if is_dir:
                # Guard against symlink directory loops
                if entry.is_symlink():
                    continue
                subdirs.append(entry_path)
            else:
                if not include_hidden and name.startswith("."):
                    continue
                if glob_re is not None and not glob_re.search(rel_posix):
                    continue
                yield entry_path

        for subdir in subdirs:
            yield from _walk(subdir, current_rules)

    yield from _walk(start_dir, matcher._rules)


def _eval_rules(rules: list[_IgnoreRule], rel_posix: str, *, is_dir: bool) -> bool:
    ignored = False
    for rule in rules:
        if rule.matches(rel_posix, is_dir):
            ignored = not rule.negated
    return ignored
