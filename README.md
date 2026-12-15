# code-search-mcp

Local AST-aware symbol index and ripgrep-style code search MCP server and CLI for AI coding agents.

`code-search-mcp` gives coding agents structured codebase navigation without dumping entire files into the context window. It runs entirely on the Python 3.10+ standard library with zero third-party runtime dependencies, strict workspace root sandboxing, `.gitignore`-aware traversal, and a stdio JSON-RPC 2.0 Model Context Protocol (MCP) server.

## Architecture

```
+---------------------------+        stdio JSON-RPC 2.0         +---------------------------+
|  MCP Client / AI Agent    | <-------------------------------> |    code-search-mcp serve  |
|  (or direct CLI user)     |    initialize / tools/list / call |    (or CLI subcommands)   |
+---------------------------+                                   +-------------+-------------+
                                                                              |
                                                                              v
                                                                +---------------------------+
                                                                |     WorkspaceSandbox      |
                                                                | - Canonical root boundary |
                                                                | - Blocks .. & symlinks    |
                                                                | - Binary & size guards    |
                                                                +-------------+-------------+
                                                                              |
                                                                              v
                                                                +---------------------------+
                                                                |    GitIgnore Walker       |
                                                                | - Nested .gitignore rules |
                                                                | - Negation (!) & globs    |
                                                                +-------------+-------------+
                                                                              |
            +-----------------+-----------------+-----------------+-----------+-----------+
            |                 |                 |                 |                       |
            v                 v                 v                 v                       v
      [search_text]     [find_symbols]    [get_outline]   [find_references]         [read_slice]
      Regex/literal     Python AST +      File skeleton   Word-boundary             Exact 1-based
      bounded context   JS/TS/Go/Rust     without bodies  usages + roles            line ranges
```

## Capabilities

- `search_text`: Regex or fixed-string search with glob filters, nested `.gitignore` support, bounded context lines, per-file caps, and long-line truncation.
- `find_symbols`: Python `ast` symbol indexer plus brace-aware JS/TS, Go, and Rust symbol extraction for classes, functions, methods, interfaces, structs, enums, traits, and type aliases, returning exact line spans, signatures, decorators, and docstrings.
- `get_outline`: File skeleton generator that prints imports, classes, signatures, docstrings, and line ranges while omitting implementation bodies.
- `find_references`: Word-boundary identifier lookup across the workspace with role classification (`definition`, `import`, `reference`).
- `read_slice`: Exact 1-indexed inclusive line range reader with bounded slice sizes and continuation offsets (`next_start_line`).
- Workspace root sandboxing: Resolves every path strictly inside `--root`, rejecting `..` traversal, external absolute paths, symlink escapes, NUL bytes, binary files, and oversized files.

## Installation

Requires Python 3.10 or newer. No external runtime packages are installed.

```bash
pip install git+https://github.com/amanhammadK/code-search-mcp.git
```

For local development:

```bash
git clone https://github.com/amanhammadK/code-search-mcp.git
cd code-search-mcp
pip install -e ".[dev]"
```

## MCP Server Setup

Run the server over stdio against a target repository root:

```bash
code-search-mcp serve --root /path/to/your/repo
```

Example MCP client configuration:

```json
{
  "mcpServers": {
    "code-search": {
      "command": "code-search-mcp",
      "args": ["serve", "--root", "/path/to/your/repo"]
    }
  }
}
```

### Exposed MCP Tools

All tools are advertised with read-only annotations (`readOnlyHint: true`, `destructiveHint: false`, `idempotentHint: true`, `openWorldHint: false`) and return both compact text output and `structuredContent`.

| Tool | Required Arguments | Purpose |
| --- | --- | --- |
| `search_text` | `pattern` | Regex or literal search with optional `path`, `glob`, `context_lines`, `max_matches` |
| `find_symbols` | none | Index classes, functions, methods, interfaces, structs, enums, traits, and types |
| `get_outline` | `path` | Render a file skeleton without function or method bodies |
| `find_references` | `identifier` | Find word-boundary identifier usages labeled by role |
| `read_slice` | `path` | Read an exact 1-indexed inclusive line range with bounded line count |

## CLI Usage Examples

List symbols across Python and Rust files:

```bash
code-search-mcp symbols --root . --kind method --query "handle|execute"
```

Sample output:

```text
src/code_search_mcp/mcp_server.py:330-372 [method] MCPServer.handle_request :: def handle_request(self, message: Any) -> dict[str, Any] | None
    doc: Process a parsed JSON-RPC 2.0 message and return a response dict or None.
src/code_search_mcp/mcp_server.py:374-398 [method] MCPServer._handle_initialize :: def _handle_initialize(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]
src/code_search_mcp/mcp_server.py:400-442 [method] MCPServer._handle_tools_call :: def _handle_tools_call(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]
src/code_search_mcp/mcp_server.py:444-502 [method] MCPServer._execute_tool :: def _execute_tool(self, tool_name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]
src/code_search_mcp/mcp_server.py:504-518 [method] MCPServer.handle_line :: def handle_line(self, raw_line: str) -> str | None
    doc: Parse and process a single newline-delimited JSON-RPC message.

5 symbol(s) across 20 file(s)
```

Inspect a file skeleton without reading its full implementation:

```bash
code-search-mcp outline src/code_search_mcp/sandbox.py --root .
```

Sample output:

```text
# src/code_search_mcp/sandbox.py (python, 162 lines)
"""Workspace root sandboxing, path validation, and safe text reading."""
from __future__ import annotations
import os
from pathlib import Path

class SandboxError(ValueError):  # L12-L13
    """Raised when a path escapes or violates the configured workspace root."""
    ...  # (1 lines)

class WorkspaceSandbox:  # L37-L162
    """Enforces strict containment of all file operations within a workspace root."""
    def __init__(self, root: str | os.PathLike[str], *, max_file_bytes: int=DEFAULT_MAX_FILE_BYTES) -> None:  # L40-L54
        ...  # (14 lines)
    def resolve_path(self, raw_path: str | os.PathLike[str], *, must_exist: bool=True, allow_dir: bool=False) -> Path:  # L75-L124
        """Resolve a user-supplied path and guarantee it stays within the workspace root."""
        ...  # (49 lines)
```

Read an exact line range after checking the outline:

```bash
code-search-mcp read src/code_search_mcp/sandbox.py --root . --start 75 --end 95
```

Search with regex, glob filter, and 1 line of context:

```bash
code-search-mcp search "ERR_INVALID_" --root . --glob "*.py" -C 1
```

Find word-boundary identifier usages as JSON:

```bash
code-search-mcp refs WorkspaceSandbox --root . --glob "*.py" --json
```

## Subcommand and Flag Reference

Common flags supported on all subcommands: `--root PATH`, `--max-file-bytes N`, `--no-gitignore`.

| Subcommand | Positional Args | Key Flags |
| --- | --- | --- |
| `serve` | none | `--root`, `--max-file-bytes`, `--no-gitignore` |
| `search` | `pattern` | `--path`, `--glob`, `-i/--ignore-case`, `-F/--fixed-strings`, `-C/--context N`, `--max-matches N`, `--max-per-file N`, `--json` |
| `symbols` | none | `--query`, `--kind`, `--path`, `--glob`, `--max-results N`, `--no-docstrings`, `--json` |
| `outline` | `path` | `--no-docstrings`, `--json` |
| `refs` | `identifier` | `--path`, `--glob`, `-i/--ignore-case`, `--max-results N`, `--json` |
| `read` | `path` | `--start N`, `--end N`, `--max-lines N`, `--no-line-numbers`, `--json` |

Exit codes: `0` on success, `1` on filesystem/sandbox/binary/size errors, `2` on invalid CLI arguments or malformed regular expressions.

## Development and Testing

```bash
ruff format --check src tests
ruff check src tests
pytest -q
```

## License

MIT License. See [LICENSE](LICENSE).
