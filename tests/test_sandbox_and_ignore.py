"""Tests for strict workspace root sandboxing and .gitignore traversal."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from code_search_mcp.ignore import walk_workspace_files
from code_search_mcp.sandbox import (
    BinaryFileError,
    FileTooLargeError,
    SandboxError,
    WorkspaceSandbox,
)


def test_sandbox_blocks_dotdot_traversal(sample_repo: Path) -> None:
    sandbox = WorkspaceSandbox(sample_repo)
    with pytest.raises(SandboxError, match="escapes workspace root"):
        sandbox.resolve_path("../outside.txt", must_exist=False)
    with pytest.raises(SandboxError, match="escapes workspace root"):
        sandbox.resolve_path("src/pkg/../../../outside.txt", must_exist=True)


def test_sandbox_blocks_absolute_external_path(
    sample_repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    external_dir = tmp_path_factory.mktemp("outside")
    secret_file = external_dir / "secret.txt"
    secret_file.write_text("top secret", encoding="utf-8")

    sandbox = WorkspaceSandbox(sample_repo)
    with pytest.raises(SandboxError, match="escapes workspace root"):
        sandbox.resolve_path(secret_file, must_exist=True)


def test_sandbox_blocks_nul_byte_and_missing_root(tmp_path: Path) -> None:
    with pytest.raises(SandboxError, match="does not exist"):
        WorkspaceSandbox(tmp_path / "does_not_exist")

    sandbox = WorkspaceSandbox(tmp_path)
    with pytest.raises(SandboxError, match="NUL byte"):
        sandbox.resolve_path("foo\x00bar.py", must_exist=False)


def test_sandbox_blocks_symlink_escape(
    sample_repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("escape_target")
    secret = outside / "secret.py"
    secret.write_text("PASSWORD = 'leak'\n", encoding="utf-8")

    link = sample_repo / "escape_link.py"
    try:
        os.symlink(secret, link)
    except OSError:
        pytest.skip("OS or privilege policy does not allow creating symlinks")

    sandbox = WorkspaceSandbox(sample_repo)
    with pytest.raises(SandboxError, match="escapes workspace root"):
        sandbox.resolve_path("escape_link.py", must_exist=True)

    # Walker must also skip symlinks pointing outside the root
    walked = {sandbox.to_relative_posix(p) for p in walk_workspace_files(sandbox)}
    assert "escape_link.py" not in walked


def test_sandbox_rejects_binary_and_oversized_files(sample_repo: Path) -> None:
    sandbox = WorkspaceSandbox(sample_repo, max_file_bytes=200)
    with pytest.raises(BinaryFileError):
        sandbox.read_text(sample_repo / "logo.bin")

    big_file = sample_repo / "big.txt"
    big_file.write_text("x" * 500, encoding="utf-8")
    with pytest.raises(FileTooLargeError):
        sandbox.read_text(big_file)


def test_gitignore_respects_negation_dirs_and_nested_rules(sample_repo: Path) -> None:
    sandbox = WorkspaceSandbox(sample_repo)
    rel_paths = {sandbox.to_relative_posix(p) for p in walk_workspace_files(sandbox)}

    assert "app.log" not in rel_paths
    assert "important.log" in rel_paths
    assert "dist/bundle.js" not in rel_paths
    assert "ignored_dir/skip.py" not in rel_paths
    assert "src/pkg/generated_stub.py" not in rel_paths
    assert "src/pkg/service.py" in rel_paths

    # Disabling gitignore reveals ignored files
    all_paths = {
        sandbox.to_relative_posix(p) for p in walk_workspace_files(sandbox, respect_gitignore=False)
    }
    assert "app.log" in all_paths
    assert "dist/bundle.js" in all_paths
    assert "src/pkg/generated_stub.py" in all_paths
