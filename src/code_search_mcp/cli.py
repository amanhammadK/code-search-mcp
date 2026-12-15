"""Command-line interface for code-search-mcp."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from code_search_mcp import __version__
from code_search_mcp.engine import CodeSearchEngine
from code_search_mcp.formatters import (
    format_file_slice,
    format_outline_result,
    format_reference_result,
    format_search_result,
    format_symbol_result,
    to_json,
)
from code_search_mcp.mcp_server import MCPServer
from code_search_mcp.sandbox import (
    DEFAULT_MAX_FILE_BYTES,
    BinaryFileError,
    FileTooLargeError,
    SandboxError,
)


def _add_common_workspace_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--root",
        default=".",
        help="Workspace root directory (default: current working directory).",
    )
    parser.add_argument(
        "--max-file-bytes",
        type=int,
        default=DEFAULT_MAX_FILE_BYTES,
        help=f"Maximum readable file size in bytes (default: {DEFAULT_MAX_FILE_BYTES}).",
    )
    parser.add_argument(
        "--no-gitignore",
        action="store_true",
        help="Do not filter files with .gitignore or default cache exclusions.",
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="code-search-mcp",
        description=(
            "Local AST-aware symbol index and ripgrep-style code search MCP server "
            "and CLI for AI coding agents."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # serve
    serve_p = subparsers.add_parser(
        "serve",
        help="Start the stdio JSON-RPC 2.0 MCP server.",
    )
    _add_common_workspace_flags(serve_p)

    # search
    search_p = subparsers.add_parser(
        "search",
        help="Search text/regex matches with optional glob and context lines.",
    )
    search_p.add_argument(
        "pattern", help="Regex pattern (or literal string with -F/--fixed-strings)."
    )
    _add_common_workspace_flags(search_p)
    search_p.add_argument("--path", help="Relative file or subdirectory within workspace.")
    search_p.add_argument("--glob", help="Glob filter (e.g. '*.py', 'src/**/*.ts').")
    search_p.add_argument(
        "-i", "--ignore-case", action="store_true", help="Case-insensitive match."
    )
    search_p.add_argument(
        "-F", "--fixed-strings", action="store_true", help="Treat pattern as a literal string."
    )
    search_p.add_argument(
        "-C", "--context", type=int, default=0, help="Lines of context before and after each match."
    )
    search_p.add_argument(
        "--max-matches",
        type=int,
        default=100,
        help="Maximum total matches returned (default: 100).",
    )
    search_p.add_argument(
        "--max-per-file",
        type=int,
        default=25,
        help="Maximum matches per file (default: 25).",
    )
    search_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    # symbols
    sym_p = subparsers.add_parser(
        "symbols",
        help="List or search code symbols (Python AST + JS/TS/Go/Rust).",
    )
    _add_common_workspace_flags(sym_p)
    sym_p.add_argument("--query", help="Regex or substring matched against symbol names.")
    sym_p.add_argument(
        "--kind",
        choices=["class", "function", "method", "interface", "struct", "enum", "trait", "type"],
        help="Filter by symbol kind.",
    )
    sym_p.add_argument("--path", help="Relative file or subdirectory within workspace.")
    sym_p.add_argument("--glob", help="Glob filter (e.g. '*.py', 'src/**/*.rs').")
    sym_p.add_argument(
        "--max-results", type=int, default=200, help="Maximum symbols returned (default: 200)."
    )
    sym_p.add_argument("--no-docstrings", action="store_true", help="Omit docstrings from output.")
    sym_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    # outline
    outline_p = subparsers.add_parser(
        "outline",
        help="Print a file skeleton without implementation bodies.",
    )
    outline_p.add_argument("path", help="Relative path to target file within workspace.")
    _add_common_workspace_flags(outline_p)
    outline_p.add_argument(
        "--no-docstrings", action="store_true", help="Omit docstrings from the skeleton."
    )
    outline_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    # refs
    refs_p = subparsers.add_parser(
        "refs",
        help="Find word-boundary occurrences of an identifier.",
    )
    refs_p.add_argument("identifier", help="Identifier name to locate.")
    _add_common_workspace_flags(refs_p)
    refs_p.add_argument("--path", help="Relative file or subdirectory within workspace.")
    refs_p.add_argument("--glob", help="Glob filter (e.g. '*.py').")
    refs_p.add_argument("-i", "--ignore-case", action="store_true", help="Case-insensitive match.")
    refs_p.add_argument(
        "--max-results", type=int, default=150, help="Maximum references returned (default: 150)."
    )
    refs_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    # read
    read_p = subparsers.add_parser(
        "read",
        help="Read an exact 1-indexed line slice from a workspace file.",
    )
    read_p.add_argument("path", help="Relative path to target file within workspace.")
    _add_common_workspace_flags(read_p)
    read_p.add_argument("--start", type=int, default=1, help="1-indexed start line (default: 1).")
    read_p.add_argument("--end", type=int, default=None, help="1-indexed end line (inclusive).")
    read_p.add_argument(
        "--max-lines", type=int, default=400, help="Maximum lines returned (default: 400)."
    )
    read_p.add_argument(
        "--no-line-numbers", action="store_true", help="Omit line number prefixes in text output."
    )
    read_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning an integer process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        engine = CodeSearchEngine(
            args.root,
            max_file_bytes=args.max_file_bytes,
            respect_gitignore=not args.no_gitignore,
        )

        if args.command == "serve":
            server = MCPServer(engine)
            return server.serve()

        if args.command == "search":
            res = engine.search_text(
                args.pattern,
                path=args.path,
                glob=args.glob,
                case_sensitive=not args.ignore_case,
                literal=args.fixed_strings,
                context_lines=args.context,
                max_matches=args.max_matches,
                max_matches_per_file=args.max_per_file,
            )
            print(to_json(res.to_dict()) if args.json else format_search_result(res))
            return 0

        if args.command == "symbols":
            include_docs = not args.no_docstrings
            res = engine.find_symbols(
                query=args.query,
                kind=args.kind,
                path=args.path,
                glob=args.glob,
                max_results=args.max_results,
            )
            if args.json:
                print(to_json(res.to_dict(include_docstrings=include_docs)))
            else:
                print(format_symbol_result(res, include_docstrings=include_docs))
            return 0

        if args.command == "outline":
            res = engine.get_outline(
                args.path,
                include_docstrings=not args.no_docstrings,
            )
            print(to_json(res.to_dict()) if args.json else format_outline_result(res))
            return 0

        if args.command == "refs":
            res = engine.find_references(
                args.identifier,
                path=args.path,
                glob=args.glob,
                case_sensitive=not args.ignore_case,
                max_results=args.max_results,
            )
            print(to_json(res.to_dict()) if args.json else format_reference_result(res))
            return 0

        if args.command == "read":
            res = engine.read_slice(
                args.path,
                start_line=args.start,
                end_line=args.end,
                max_lines=args.max_lines,
            )
            if args.json:
                print(to_json(res.to_dict()))
            else:
                print(format_file_slice(res, line_numbers=not args.no_line_numbers))
            return 0

    except (SandboxError, BinaryFileError, FileTooLargeError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
