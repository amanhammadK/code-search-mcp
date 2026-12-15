"""Stdio JSON-RPC 2.0 Model Context Protocol (MCP) server implementation."""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from code_search_mcp.engine import CodeSearchEngine
from code_search_mcp.formatters import (
    format_file_slice,
    format_outline_result,
    format_reference_result,
    format_search_result,
    format_symbol_result,
)
from code_search_mcp.sandbox import BinaryFileError, FileTooLargeError, SandboxError

SERVER_NAME = "code-search-mcp"
SERVER_VERSION = "0.1.0"
SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2025-03-26"

# Standard JSON-RPC 2.0 error codes
ERR_PARSE = -32700
ERR_INVALID_REQUEST = -32600
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL = -32603

_READ_ONLY_ANNOTATIONS: dict[str, Any] = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "search_text",
        "title": "Search Workspace Text",
        "description": (
            "Search files in the sandboxed workspace using a regular expression or "
            "literal string, respecting .gitignore rules and optional glob filters, "
            "with bounded matches and context lines."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "pattern": {
                    "type": "string",
                    "description": "Regular expression (or literal string when literal=true).",
                },
                "path": {
                    "type": "string",
                    "description": "Optional relative file or directory within the workspace.",
                },
                "glob": {
                    "type": "string",
                    "description": "Optional file glob filter such as '*.py' or 'src/**/*.ts'.",
                },
                "case_sensitive": {
                    "type": "boolean",
                    "default": True,
                    "description": "Whether matching is case-sensitive.",
                },
                "literal": {
                    "type": "boolean",
                    "default": False,
                    "description": "Treat pattern as a fixed literal string instead of regex.",
                },
                "context_lines": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 20,
                    "default": 0,
                    "description": "Number of context lines before and after each match.",
                },
                "max_matches": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 1000,
                    "default": 100,
                    "description": "Maximum total matches returned.",
                },
                "max_matches_per_file": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 200,
                    "default": 25,
                    "description": "Maximum matches returned per file.",
                },
                "respect_gitignore": {
                    "type": "boolean",
                    "default": True,
                    "description": "Honor .gitignore files and default cache ignores.",
                },
            },
            "required": ["pattern"],
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY_ANNOTATIONS,
    },
    {
        "name": "find_symbols",
        "title": "Find Code Symbols",
        "description": (
            "Index and search code symbols (classes, functions, methods, interfaces, "
            "structs, enums, traits, types) across Python (AST) and JS/TS/Go/Rust files "
            "with exact line spans, signatures, and docstrings."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Optional case-insensitive regex or substring matched against symbol names.",
                },
                "kind": {
                    "type": "string",
                    "enum": [
                        "class",
                        "function",
                        "method",
                        "interface",
                        "struct",
                        "enum",
                        "trait",
                        "type",
                    ],
                    "description": "Optional symbol kind filter.",
                },
                "path": {
                    "type": "string",
                    "description": "Optional relative file or directory within the workspace.",
                },
                "glob": {
                    "type": "string",
                    "description": "Optional file glob filter such as '*.py' or 'pkg/**/*.go'.",
                },
                "max_results": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 1000,
                    "default": 200,
                    "description": "Maximum number of symbols returned.",
                },
                "include_docstrings": {
                    "type": "boolean",
                    "default": True,
                    "description": "Include extracted docstrings/doc-comments in output.",
                },
                "respect_gitignore": {
                    "type": "boolean",
                    "default": True,
                    "description": "Honor .gitignore rules during workspace scan.",
                },
            },
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY_ANNOTATIONS,
    },
    {
        "name": "get_outline",
        "title": "Get File Outline",
        "description": (
            "Return a compact structural skeleton of a single file (signatures, "
            "classes, methods, docstrings, and line spans) without implementation bodies."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative path to the file inside the workspace.",
                },
                "include_docstrings": {
                    "type": "boolean",
                    "default": True,
                    "description": "Include first-line docstrings in the skeleton.",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY_ANNOTATIONS,
    },
    {
        "name": "find_references",
        "title": "Find Identifier References",
        "description": (
            "Find word-boundary occurrences of an identifier across the workspace, "
            "labeled by role (definition, import, reference)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "identifier": {
                    "type": "string",
                    "description": "Single programming identifier to search for.",
                },
                "path": {
                    "type": "string",
                    "description": "Optional relative file or directory scope.",
                },
                "glob": {
                    "type": "string",
                    "description": "Optional file glob filter.",
                },
                "case_sensitive": {
                    "type": "boolean",
                    "default": True,
                    "description": "Whether identifier matching is case-sensitive.",
                },
                "max_results": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 1000,
                    "default": 150,
                    "description": "Maximum number of references returned.",
                },
                "respect_gitignore": {
                    "type": "boolean",
                    "default": True,
                    "description": "Honor .gitignore rules during workspace scan.",
                },
            },
            "required": ["identifier"],
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY_ANNOTATIONS,
    },
    {
        "name": "read_slice",
        "title": "Read File Line Slice",
        "description": (
            "Read an exact 1-indexed inclusive line range from a workspace text file "
            "with strict root sandboxing and bounded line count."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative path to the file inside the workspace.",
                },
                "start_line": {
                    "type": "integer",
                    "minimum": 1,
                    "default": 1,
                    "description": "1-indexed start line (inclusive).",
                },
                "end_line": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "1-indexed end line (inclusive). Omit to read up to max_lines.",
                },
                "max_lines": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 2000,
                    "default": 400,
                    "description": "Maximum number of lines returned in a single slice.",
                },
                "line_numbers": {
                    "type": "boolean",
                    "default": True,
                    "description": "Prefix each line with its 1-indexed line number.",
                },
            },
            "required": ["path"],
            "additionalProperties": False,
        },
        "annotations": _READ_ONLY_ANNOTATIONS,
    },
]

_TOOL_SCHEMAS = {tool["name"]: tool["inputSchema"] for tool in TOOL_DEFINITIONS}


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(
    req_id: Any,
    code: int,
    message: str,
    data: Any | None = None,
) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _validate_arguments(tool_name: str, arguments: dict[str, Any]) -> None:
    schema = _TOOL_SCHEMAS[tool_name]
    props: dict[str, Any] = schema.get("properties", {})
    required: list[str] = schema.get("required", [])

    for req_key in required:
        if req_key not in arguments or arguments[req_key] is None:
            raise ValueError(f"Missing required argument: {req_key!r}")

    for key, value in arguments.items():
        if key not in props:
            raise ValueError(f"Unknown argument {key!r} for tool {tool_name!r}")
        if value is None:
            continue
        prop_type = props[key].get("type")
        if prop_type == "string" and not isinstance(value, str):
            raise ValueError(f"Argument {key!r} must be a string")
        if prop_type == "boolean" and not isinstance(value, bool):
            raise ValueError(f"Argument {key!r} must be a boolean")
        if prop_type == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
            raise ValueError(f"Argument {key!r} must be an integer")
        if "enum" in props[key] and value not in props[key]["enum"]:
            allowed = ", ".join(props[key]["enum"])
            raise ValueError(f"Argument {key!r} must be one of: {allowed}")


class MCPServer:
    """Stdio JSON-RPC 2.0 MCP server wrapping CodeSearchEngine."""

    def __init__(self, engine: CodeSearchEngine) -> None:
        self.engine = engine
        self._initialized = False

    def handle_request(self, message: Any) -> dict[str, Any] | None:
        """Process a parsed JSON-RPC 2.0 message and return a response dict or None."""
        if not isinstance(message, dict):
            return _jsonrpc_error(None, ERR_INVALID_REQUEST, "Invalid JSON-RPC request object")

        is_notification = "id" not in message
        req_id = message.get("id")

        if message.get("jsonrpc") != "2.0":
            if is_notification:
                return None
            return _jsonrpc_error(req_id, ERR_INVALID_REQUEST, "Missing or invalid jsonrpc version")

        method = message.get("method")
        if not isinstance(method, str) or not method:
            if is_notification:
                return None
            return _jsonrpc_error(req_id, ERR_INVALID_REQUEST, "Missing or invalid method name")

        params = message.get("params", {})
        if params is None:
            params = {}
        if not isinstance(params, dict):
            if is_notification:
                return None
            return _jsonrpc_error(req_id, ERR_INVALID_PARAMS, "Params must be a JSON object")

        # Handle notifications (never reply to notifications)
        if is_notification:
            if method == "notifications/initialized":
                self._initialized = True
            return None

        if method == "initialize":
            return self._handle_initialize(req_id, params)
        if method == "ping":
            return _jsonrpc_result(req_id, {})
        if method == "tools/list":
            return _jsonrpc_result(req_id, {"tools": TOOL_DEFINITIONS})
        if method == "tools/call":
            return self._handle_tools_call(req_id, params)

        return _jsonrpc_error(req_id, ERR_METHOD_NOT_FOUND, f"Method not found: {method}")

    def _handle_initialize(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        requested_version = params.get("protocolVersion")
        if isinstance(requested_version, str) and requested_version in SUPPORTED_PROTOCOL_VERSIONS:
            protocol_version = requested_version
        else:
            protocol_version = DEFAULT_PROTOCOL_VERSION

        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": protocol_version,
                "capabilities": {
                    "tools": {"listChanged": False},
                },
                "serverInfo": {
                    "name": SERVER_NAME,
                    "version": SERVER_VERSION,
                },
                "instructions": (
                    "Use find_symbols or get_outline to inspect structure before "
                    "calling read_slice on exact line ranges. All paths are restricted "
                    "to the configured workspace root."
                ),
            },
        )

    def _handle_tools_call(self, req_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name:
            return _jsonrpc_error(req_id, ERR_INVALID_PARAMS, "tools/call requires a string 'name'")

        if tool_name not in _TOOL_SCHEMAS:
            return _jsonrpc_error(req_id, ERR_INVALID_PARAMS, f"Unknown tool: {tool_name}")

        arguments = params.get("arguments", {})
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return _jsonrpc_error(
                req_id, ERR_INVALID_PARAMS, "tools/call 'arguments' must be a JSON object"
            )

        try:
            _validate_arguments(tool_name, arguments)
            text, structured = self._execute_tool(tool_name, arguments)
            return _jsonrpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": text}],
                    "structuredContent": structured,
                    "isError": False,
                },
            )
        except (
            SandboxError,
            BinaryFileError,
            FileTooLargeError,
            FileNotFoundError,
            ValueError,
        ) as exc:
            return _jsonrpc_result(
                req_id,
                {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            )
        except Exception as exc:  # pragma: no cover - defensive guard
            return _jsonrpc_error(req_id, ERR_INTERNAL, f"Internal tool error: {exc}")

    def _execute_tool(self, tool_name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        if tool_name == "search_text":
            res = self.engine.search_text(
                args["pattern"],
                path=args.get("path"),
                glob=args.get("glob"),
                case_sensitive=args.get("case_sensitive", True),
                literal=args.get("literal", False),
                context_lines=args.get("context_lines", 0),
                max_matches=args.get("max_matches", 100),
                max_matches_per_file=args.get("max_matches_per_file", 25),
                respect_gitignore=args.get("respect_gitignore"),
            )
            return format_search_result(res), res.to_dict()

        if tool_name == "find_symbols":
            include_docstrings = args.get("include_docstrings", True)
            res = self.engine.find_symbols(
                query=args.get("query"),
                kind=args.get("kind"),
                path=args.get("path"),
                glob=args.get("glob"),
                max_results=args.get("max_results", 200),
                respect_gitignore=args.get("respect_gitignore"),
            )
            return (
                format_symbol_result(res, include_docstrings=include_docstrings),
                res.to_dict(include_docstrings=include_docstrings),
            )

        if tool_name == "get_outline":
            res = self.engine.get_outline(
                args["path"],
                include_docstrings=args.get("include_docstrings", True),
            )
            return format_outline_result(res), res.to_dict()

        if tool_name == "find_references":
            res = self.engine.find_references(
                args["identifier"],
                path=args.get("path"),
                glob=args.get("glob"),
                case_sensitive=args.get("case_sensitive", True),
                max_results=args.get("max_results", 150),
                respect_gitignore=args.get("respect_gitignore"),
            )
            return format_reference_result(res), res.to_dict()

        if tool_name == "read_slice":
            line_numbers = args.get("line_numbers", True)
            res = self.engine.read_slice(
                args["path"],
                start_line=args.get("start_line", 1),
                end_line=args.get("end_line"),
                max_lines=args.get("max_lines", 400),
            )
            return format_file_slice(res, line_numbers=line_numbers), res.to_dict()

        raise ValueError(f"Unsupported tool: {tool_name}")

    def handle_line(self, raw_line: str) -> str | None:
        """Parse and process a single newline-delimited JSON-RPC message."""
        stripped = raw_line.strip()
        if not stripped:
            return None
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            err = _jsonrpc_error(None, ERR_PARSE, f"Parse error: {exc.msg}")
            return json.dumps(err, ensure_ascii=False)

        response = self.handle_request(parsed)
        if response is None:
            return None
        return json.dumps(response, ensure_ascii=False)

    def serve(
        self,
        stdin: TextIO | None = None,
        stdout: TextIO | None = None,
    ) -> int:
        """Run the blocking newline-delimited JSON-RPC stdio server loop."""
        in_stream = sys.stdin if stdin is None else stdin
        out_stream = sys.stdout if stdout is None else stdout

        for raw_line in in_stream:
            reply = self.handle_line(raw_line)
            if reply is not None:
                out_stream.write(reply + "\n")
                out_stream.flush()
        return 0
