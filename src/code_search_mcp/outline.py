"""File skeleton outline generator omitting implementation bodies."""

from __future__ import annotations

import ast
import contextlib
import re

from code_search_mcp.models import OutlineResult, Symbol
from code_search_mcp.sandbox import WorkspaceSandbox
from code_search_mcp.symbols import detect_language, extract_symbols_from_text

_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$")


def _first_doc_line(docstring: str | None) -> str | None:
    if not docstring:
        return None
    for line in docstring.splitlines():
        cleaned = line.strip()
        if cleaned:
            return cleaned
    return None


def _render_python_outline(
    source: str,
    rel_path: str,
    include_docstrings: bool,
) -> tuple[str, tuple[Symbol, ...], str | None]:
    symbols, parse_error = extract_symbols_from_text(source, rel_path, "python")
    if parse_error:
        return f"# Failed to parse {rel_path}: {parse_error}", (), parse_error

    tree = ast.parse(source, filename=rel_path)
    out_lines: list[str] = [f"# {rel_path} (python, {len(source.splitlines())} lines)"]

    module_doc = _first_doc_line(ast.get_docstring(tree)) if include_docstrings else None
    if module_doc:
        out_lines.append(f'"""{module_doc}"""')

    # Summarize top-level imports compactly
    import_lines: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            try:
                import_lines.append(ast.unparse(node))
            except Exception:
                continue
    if import_lines:
        if len(import_lines) <= 6:
            out_lines.extend(import_lines)
        else:
            out_lines.extend(import_lines[:4])
            out_lines.append(f"# ... ({len(import_lines) - 4} more imports)")

    # Build lookup by (start_line, qualified_name) or render via AST walk for exact nesting
    def _emit_body(stmts: list[ast.stmt], indent: int) -> None:
        pad = " " * indent
        for node in stmts:
            if isinstance(node, ast.ClassDef):
                out_lines.append("")
                for dec in node.decorator_list:
                    with contextlib.suppress(Exception):
                        out_lines.append(f"{pad}@{ast.unparse(dec)}")
                bases = [ast.unparse(b) for b in node.bases]
                base_str = f"({', '.join(bases)})" if bases else ""
                start = node.lineno
                end = node.end_lineno or node.lineno
                out_lines.append(f"{pad}class {node.name}{base_str}:  # L{start}-L{end}")
                doc = _first_doc_line(ast.get_docstring(node)) if include_docstrings else None
                if doc:
                    out_lines.append(f'{pad}    """{doc}"""')
                nested = [
                    child
                    for child in node.body
                    if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                ]
                if nested:
                    _emit_body(nested, indent + 4)
                else:
                    body_lines = max(0, end - start)
                    out_lines.append(f"{pad}    ...  # ({body_lines} lines)")

            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if indent == 0:
                    out_lines.append("")
                for dec in node.decorator_list:
                    with contextlib.suppress(Exception):
                        out_lines.append(f"{pad}@{ast.unparse(dec)}")
                prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                args = ast.unparse(node.args)
                ret = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
                start = node.lineno
                end = node.end_lineno or node.lineno
                out_lines.append(f"{pad}{prefix} {node.name}({args}){ret}:  # L{start}-L{end}")
                doc = _first_doc_line(ast.get_docstring(node)) if include_docstrings else None
                if doc:
                    out_lines.append(f'{pad}    """{doc}"""')
                nested = [
                    child
                    for child in node.body
                    if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                ]
                if nested:
                    _emit_body(nested, indent + 4)
                else:
                    body_lines = max(0, end - start)
                    out_lines.append(f"{pad}    ...  # ({body_lines} lines)")

    _emit_body(tree.body, 0)
    return "\n".join(out_lines).strip(), tuple(symbols), None


def _render_generic_code_outline(
    source: str,
    rel_path: str,
    language: str,
    include_docstrings: bool,
) -> tuple[str, tuple[Symbol, ...], str | None]:
    symbols, parse_error = extract_symbols_from_text(source, rel_path, language)
    total_lines = len(source.splitlines())
    out_lines: list[str] = [f"// {rel_path} ({language}, {total_lines} lines)"]
    for sym in symbols:
        indent = "  " if sym.parent else ""
        if include_docstrings:
            doc = _first_doc_line(sym.docstring)
            if doc:
                out_lines.append(f"{indent}// {doc}")
        out_lines.append(
            f"{indent}{sym.signature}  // [{sym.kind}] L{sym.start_line}-L{sym.end_line}"
        )
    if not symbols:
        out_lines.append("// (no top-level symbols detected)")
    return "\n".join(out_lines), tuple(symbols), parse_error


def _render_markdown_outline(source: str, rel_path: str) -> OutlineResult:
    lines = source.splitlines()
    out_lines = [f"# {rel_path} (markdown, {len(lines)} lines)"]
    symbols: list[Symbol] = []
    for idx, line in enumerate(lines):
        m = _MD_HEADING_RE.match(line)
        if m:
            hashes, title = m.group(1), m.group(2).strip()
            line_no = idx + 1
            out_lines.append(f"{hashes} {title}  (L{line_no})")
            symbols.append(
                Symbol(
                    name=title,
                    qualified_name=title,
                    kind=f"h{len(hashes)}",
                    language="markdown",
                    path=rel_path,
                    start_line=line_no,
                    end_line=line_no,
                    signature=f"{hashes} {title}",
                )
            )
    return OutlineResult(
        path=rel_path,
        language="markdown",
        total_lines=len(lines),
        symbols=tuple(symbols),
        outline="\n".join(out_lines),
    )


def get_outline(
    sandbox: WorkspaceSandbox,
    path: str,
    *,
    include_docstrings: bool = True,
) -> OutlineResult:
    """Return a structured file skeleton without implementation bodies."""
    resolved = sandbox.resolve_path(path, must_exist=True, allow_dir=False)
    rel_path = sandbox.to_relative_posix(resolved)
    source = sandbox.read_text(resolved)
    total_lines = len(source.splitlines())

    if resolved.suffix.lower() in (".md", ".markdown"):
        return _render_markdown_outline(source, rel_path)

    language = detect_language(resolved)
    if language == "python":
        outline_text, symbols, parse_error = _render_python_outline(
            source, rel_path, include_docstrings=include_docstrings
        )
        return OutlineResult(
            path=rel_path,
            language="python",
            total_lines=total_lines,
            symbols=symbols,
            outline=outline_text,
            parse_error=parse_error,
        )

    if language is not None:
        outline_text, symbols, parse_error = _render_generic_code_outline(
            source, rel_path, language, include_docstrings=include_docstrings
        )
        return OutlineResult(
            path=rel_path,
            language=language,
            total_lines=total_lines,
            symbols=symbols,
            outline=outline_text,
            parse_error=parse_error,
        )

    # Fallback for unsupported text formats: return concise file header summary
    preview = source.splitlines()[:10]
    header = [f"# {rel_path} (text, {total_lines} lines)"]
    header.extend(f"L{i + 1}: {ln[:160]}" for i, ln in enumerate(preview))
    if total_lines > 10:
        header.append(f"# ... ({total_lines - 10} more lines)")
    return OutlineResult(
        path=rel_path,
        language="text",
        total_lines=total_lines,
        symbols=(),
        outline="\n".join(header),
    )
