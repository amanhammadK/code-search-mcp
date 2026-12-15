"""End-to-end tests for the stdio JSON-RPC 2.0 MCP server."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

from code_search_mcp.engine import CodeSearchEngine
from code_search_mcp.mcp_server import (
    ERR_INVALID_PARAMS,
    ERR_INVALID_REQUEST,
    ERR_METHOD_NOT_FOUND,
    ERR_PARSE,
    MCPServer,
)


def _send_lines(
    server: MCPServer, messages: list[dict[str, object] | str]
) -> list[dict[str, object]]:
    raw_lines: list[str] = []
    for msg in messages:
        raw_lines.append(msg if isinstance(msg, str) else json.dumps(msg))
    stdin = io.StringIO("\n".join(raw_lines) + "\n")
    stdout = io.StringIO()
    rc = server.serve(stdin=stdin, stdout=stdout)
    assert rc == 0
    output_lines = [line for line in stdout.getvalue().splitlines() if line.strip()]
    return [json.loads(line) for line in output_lines]


def test_mcp_initialize_ping_and_tools_list(sample_repo: Path) -> None:
    server = MCPServer(CodeSearchEngine(sample_repo))
    responses = _send_lines(
        server,
        [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "clientInfo": {"name": "pytest"}},
            },
            {
                "jsonrpc": "2.0",
                "method": "notifications/initialized",
            },
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "ping",
            },
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/list",
            },
        ],
    )

    # Notification produced no response, so exactly 3 responses returned
    assert len(responses) == 3

    init_res = responses[0]
    assert init_res["id"] == 1
    assert init_res["result"]["protocolVersion"] == "2025-03-26"
    assert init_res["result"]["serverInfo"]["name"] == "code-search-mcp"
    assert "tools" in init_res["result"]["capabilities"]

    assert responses[1] == {"jsonrpc": "2.0", "id": 2, "result": {}}

    tools = responses[2]["result"]["tools"]
    tool_names = [t["name"] for t in tools]
    assert tool_names == [
        "search_text",
        "find_symbols",
        "get_outline",
        "find_references",
        "read_slice",
    ]
    for tool in tools:
        assert tool["inputSchema"]["type"] == "object"
        assert tool["annotations"]["readOnlyHint"] is True
        assert tool["annotations"]["destructiveHint"] is False


def test_mcp_tools_call_all_five_tools_and_sandbox_error(sample_repo: Path) -> None:
    server = MCPServer(CodeSearchEngine(sample_repo))
    responses = _send_lines(
        server,
        [
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "tools/call",
                "params": {
                    "name": "search_text",
                    "arguments": {"pattern": "send_receipt", "glob": "*.py", "context_lines": 1},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "find_symbols",
                    "arguments": {"query": "Indexer", "glob": "*.rs"},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {
                    "name": "get_outline",
                    "arguments": {"path": "src/pkg/service.py"},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 13,
                "method": "tools/call",
                "params": {
                    "name": "find_references",
                    "arguments": {"identifier": "compute_total", "glob": "*.py"},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 14,
                "method": "tools/call",
                "params": {
                    "name": "read_slice",
                    "arguments": {"path": "src/pkg/service.py", "start_line": 6, "end_line": 8},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 15,
                "method": "tools/call",
                "params": {
                    "name": "read_slice",
                    "arguments": {"path": "../../etc/passwd", "start_line": 1, "end_line": 5},
                },
            },
        ],
    )

    assert len(responses) == 6
    assert responses[0]["result"]["isError"] is False
    assert responses[0]["result"]["structuredContent"]["total_matches"] == 1

    assert responses[1]["result"]["isError"] is False
    rs_names = {s["qualified_name"] for s in responses[1]["result"]["structuredContent"]["symbols"]}
    assert "Indexer" in rs_names
    assert "Indexer::new" in rs_names

    assert responses[2]["result"]["isError"] is False
    assert "class Invoice:" in responses[2]["result"]["content"][0]["text"]

    assert responses[3]["result"]["isError"] is False
    assert responses[3]["result"]["structuredContent"]["total_references"] == 4

    assert responses[4]["result"]["isError"] is False
    assert "@dataclass" in responses[4]["result"]["content"][0]["text"]

    # Path traversal reported cleanly as MCP tool error
    assert responses[5]["result"]["isError"] is True
    assert "escapes workspace root" in responses[5]["result"]["content"][0]["text"]


def test_mcp_jsonrpc_error_codes(sample_repo: Path) -> None:
    server = MCPServer(CodeSearchEngine(sample_repo))
    responses = _send_lines(
        server,
        [
            "{not valid json",
            {"jsonrpc": "1.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "id": 2, "method": "unknown/method"},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "no_such_tool", "arguments": {}},
            },
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "read_slice",
                    "arguments": {"path": "src/pkg/service.py", "start_line": True},
                },
            },
        ],
    )

    assert responses[0]["error"]["code"] == ERR_PARSE
    assert responses[1]["error"]["code"] == ERR_INVALID_REQUEST
    assert responses[2]["error"]["code"] == ERR_METHOD_NOT_FOUND
    assert responses[3]["error"]["code"] == ERR_INVALID_PARAMS
    # Bool passed where integer required -> caught by argument validation as tool isError
    assert responses[4]["result"]["isError"] is True
    assert "must be an integer" in responses[4]["result"]["content"][0]["text"]


def test_mcp_serve_subprocess_end_to_end(sample_repo: Path) -> None:
    """Spawn `python -m code_search_mcp serve` and exchange real stdio JSON-RPC messages."""
    src_dir = Path(__file__).resolve().parents[1] / "src"
    env = dict(os.environ)
    existing_py = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{existing_py}" if existing_py else str(src_dir)

    messages = (
        "\n".join(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": "init-1",
                        "method": "initialize",
                        "params": {"protocolVersion": "2024-11-05"},
                    }
                ),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": "call-1",
                        "method": "tools/call",
                        "params": {
                            "name": "find_symbols",
                            "arguments": {"path": "cmd/worker.go", "kind": "method"},
                        },
                    }
                ),
            ]
        )
        + "\n"
    )

    proc = subprocess.run(
        [sys.executable, "-m", "code_search_mcp", "serve", "--root", str(sample_repo)],
        input=messages,
        text=True,
        capture_output=True,
        env=env,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 2

    init_reply = json.loads(lines[0])
    assert init_reply["id"] == "init-1"
    assert init_reply["result"]["protocolVersion"] == "2024-11-05"

    call_reply = json.loads(lines[1])
    assert call_reply["id"] == "call-1"
    assert call_reply["result"]["isError"] is False
    symbols = call_reply["result"]["structuredContent"]["symbols"]
    assert len(symbols) == 1
    assert symbols[0]["qualified_name"] == "Worker.Start"
