"""Local AST-aware symbol index and ripgrep-style code search MCP server."""

from __future__ import annotations

from code_search_mcp.engine import CodeSearchEngine
from code_search_mcp.mcp_server import MCPServer
from code_search_mcp.sandbox import (
    BinaryFileError,
    FileTooLargeError,
    SandboxError,
    WorkspaceSandbox,
)

__version__ = "0.1.0"

__all__ = [
    "BinaryFileError",
    "CodeSearchEngine",
    "FileTooLargeError",
    "MCPServer",
    "SandboxError",
    "WorkspaceSandbox",
    "__version__",
]
