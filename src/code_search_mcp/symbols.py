"""AST-aware Python symbol extraction and brace-aware JS/TS/Go/Rust symbol indexing."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from code_search_mcp.ignore import walk_workspace_files
from code_search_mcp.models import Symbol, SymbolResult
from code_search_mcp.sandbox import BinaryFileError, FileTooLargeError, WorkspaceSandbox

EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".go": "go",
    ".rs": "rust",
}

DEFAULT_MAX_SYMBOLS = 200
MAX_DOCSTRING_CHARS = 300


def detect_language(path: Path | str) -> str | None:
    """Detect supported programming language from file extension."""
    suffix = Path(path).suffix.lower()
    return EXTENSION_LANGUAGE_MAP.get(suffix)


def _clean_docstring(raw: str | None) -> str | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_DOCSTRING_CHARS:
        return cleaned[: MAX_DOCSTRING_CHARS - 3].rstrip() + "..."
    return cleaned


def _format_python_args(args: ast.arguments) -> str:
    """Format Python function arguments cleanly using ast.unparse."""
    try:
        return ast.unparse(args)
    except Exception:
        names = [a.arg for a in args.posonlyargs + args.args]
        if args.vararg:
            names.append("*" + args.vararg.arg)
        names.extend(a.arg for a in args.kwonlyargs)
        if args.kwarg:
            names.append("**" + args.kwarg.arg)
        return ", ".join(names)


def _python_class_signature(node: ast.ClassDef) -> str:
    bases: list[str] = []
    for base in node.bases:
        try:
            bases.append(ast.unparse(base))
        except Exception:
            bases.append("...")
    for kw in node.keywords:
        try:
            val = ast.unparse(kw.value)
        except Exception:
            val = "..."
        bases.append(f"{kw.arg}={val}" if kw.arg else f"**{val}")
    if bases:
        return f"class {node.name}({', '.join(bases)})"
    return f"class {node.name}"


def _python_func_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    params = _format_python_args(node.args)
    ret = ""
    if node.returns is not None:
        try:
            ret = f" -> {ast.unparse(node.returns)}"
        except Exception:
            ret = ""
    return f"{prefix} {node.name}({params}){ret}"


def _python_decorators(
    node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
) -> tuple[str, ...]:
    result: list[str] = []
    for dec in node.decorator_list:
        try:
            result.append(f"@{ast.unparse(dec)}")
        except Exception:
            continue
    return tuple(result)


def extract_python_symbols(source: str, rel_path: str) -> tuple[list[Symbol], str | None]:
    """Extract classes, functions, and methods from Python source using the stdlib AST."""
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError as exc:
        return [], f"{rel_path}:{exc.lineno or 1}: SyntaxError: {exc.msg}"

    symbols: list[Symbol] = []

    def _visit(
        body: list[ast.stmt],
        parent_stack: list[tuple[str, str]],
    ) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                parent_qual = ".".join(name for name, _ in parent_stack) or None
                qual = f"{parent_qual}.{node.name}" if parent_qual else node.name
                start_line = node.lineno
                if node.decorator_list:
                    start_line = min(start_line, *(d.lineno for d in node.decorator_list))
                end_line = node.end_lineno or node.lineno
                symbols.append(
                    Symbol(
                        name=node.name,
                        qualified_name=qual,
                        kind="class",
                        language="python",
                        path=rel_path,
                        start_line=start_line,
                        end_line=end_line,
                        signature=_python_class_signature(node),
                        parent=parent_qual,
                        docstring=_clean_docstring(ast.get_docstring(node)),
                        decorators=_python_decorators(node),
                    )
                )
                _visit(node.body, [*parent_stack, (node.name, "class")])

            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                parent_qual = ".".join(name for name, _ in parent_stack) or None
                qual = f"{parent_qual}.{node.name}" if parent_qual else node.name
                in_class = bool(parent_stack and parent_stack[-1][1] == "class")
                kind = "method" if in_class else "function"
                start_line = node.lineno
                if node.decorator_list:
                    start_line = min(start_line, *(d.lineno for d in node.decorator_list))
                end_line = node.end_lineno or node.lineno
                symbols.append(
                    Symbol(
                        name=node.name,
                        qualified_name=qual,
                        kind=kind,
                        language="python",
                        path=rel_path,
                        start_line=start_line,
                        end_line=end_line,
                        signature=_python_func_signature(node),
                        parent=parent_qual,
                        docstring=_clean_docstring(ast.get_docstring(node)),
                        decorators=_python_decorators(node),
                    )
                )
                _visit(node.body, [*parent_stack, (node.name, kind)])

    _visit(tree.body, [])
    return symbols, None


def _strip_comments_and_strings(line: str, in_block_comment: bool) -> tuple[str, bool]:
    """Strip single-line/block comments and string literals for brace counting."""
    out: list[str] = []
    i = 0
    n = len(line)
    in_quote: str | None = None

    while i < n:
        ch = line[i]
        nxt = line[i + 1] if i + 1 < n else ""
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_quote:
            if ch == "\\" and in_quote != "`":
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch == "/" and nxt == "/":
            break
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch in ('"', "'", "`"):
            in_quote = ch
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out), in_block_comment


def _find_block_end(lines: list[str], start_idx: int) -> int:
    """Find 1-based end line of a `{ ... }` block starting at or shortly after `start_idx`."""
    depth = 0
    saw_open = False
    in_block_comment = False
    max_scan_for_open = min(len(lines), start_idx + 8)

    for idx in range(start_idx, len(lines)):
        if not saw_open and idx >= max_scan_for_open:
            return start_idx + 1
        code, in_block_comment = _strip_comments_and_strings(lines[idx], in_block_comment)
        for ch in code:
            if ch == "{":
                depth += 1
                saw_open = True
            elif ch == "}":
                depth -= 1
                if saw_open and depth <= 0:
                    return idx + 1
        if not saw_open and ";" in code:
            return idx + 1
    return start_idx + 1


def _extract_leading_doc_comment(lines: list[str], start_idx: int, style: str) -> str | None:
    """Extract preceding JSDoc (/** ... */) or line doc comments (// or ///)."""
    idx = start_idx - 1
    while idx >= 0 and not lines[idx].strip():
        # Stop if more than one blank line separates doc comment from declaration.
        if idx < start_idx - 1:
            return None
        idx -= 1
    if idx < 0:
        return None

    stripped = lines[idx].strip()
    if style in ("javascript", "typescript"):
        if stripped.endswith("*/"):
            doc_lines: list[str] = []
            while idx >= 0:
                cur = lines[idx].strip()
                doc_lines.append(cur)
                if cur.startswith("/**"):
                    doc_lines.reverse()
                    cleaned: list[str] = []
                    for dl in doc_lines:
                        dl = re.sub(r"^/\*\*?", "", dl)
                        dl = re.sub(r"\*/$", "", dl)
                        dl = re.sub(r"^\*\s?", "", dl.strip())
                        if dl:
                            cleaned.append(dl)
                    return _clean_docstring("\n".join(cleaned))
                if cur.startswith("/*"):
                    return None
                idx -= 1
        return None

    prefix = "///" if style == "rust" else "//"
    if stripped.startswith(prefix):
        doc_lines = []
        while idx >= 0 and lines[idx].strip().startswith(prefix):
            text = lines[idx].strip()[len(prefix) :].strip()
            doc_lines.append(text)
            idx -= 1
        doc_lines.reverse()
        return _clean_docstring("\n".join(doc_lines))
    return None


# JavaScript / TypeScript regex patterns
_JS_CLASS_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)\b[^{]*"
)
_JS_INTERFACE_RE = re.compile(r"^\s*(?:export\s+)?interface\s+([A-Za-z_$][\w$]*)\b[^{]*")
_JS_ENUM_RE = re.compile(r"^\s*(?:export\s+)?(?:const\s+)?enum\s+([A-Za-z_$][\w$]*)\b[^{]*")
_JS_TYPE_RE = re.compile(r"^\s*(?:export\s+)?type\s+([A-Za-z_$][\w$]*)(?:<[^>]*>)?\s*=")
_JS_FUNC_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\([^)]*\)(?:\s*:\s*[^{=;]+)?"
)
_JS_ARROW_RE = re.compile(
    r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::\s*[^=]+)?=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::\s*[^=]+)?=>"
)
_JS_METHOD_RE = re.compile(
    r"^\s*(?:(?:public|private|protected|static|readonly|override|abstract|async|get|set)\s+)*([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\([^)]*\)(?:\s*:\s*[^{;]+)?\s*\{"
)
_JS_METHOD_SKIP_NAMES = frozenset(
    {"if", "for", "while", "switch", "catch", "function", "return", "else", "do", "try"}
)


def extract_js_ts_symbols(source: str, rel_path: str, language: str) -> list[Symbol]:
    """Extract classes, interfaces, types, enums, functions, and class methods from JS/TS."""
    lines = source.splitlines()
    symbols: list[Symbol] = []
    # Track active enclosing class spans as (class_name, end_line_1based)
    class_stack: list[tuple[str, int]] = []

    for idx, line in enumerate(lines):
        line_no = idx + 1
        while class_stack and line_no > class_stack[-1][1]:
            class_stack.pop()

        stripped = line.strip()
        if (
            not stripped
            or stripped.startswith("//")
            or stripped.startswith("/*")
            or stripped.startswith("*")
        ):
            continue

        sig_text = stripped.rstrip("{").strip()

        if m := _JS_CLASS_RE.match(line):
            name = m.group(1)
            end_line = _find_block_end(lines, idx)
            parent = class_stack[-1][0] if class_stack else None
            qual = f"{parent}.{name}" if parent else name
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=qual,
                    kind="class",
                    language=language,
                    path=rel_path,
                    start_line=line_no,
                    end_line=end_line,
                    signature=sig_text,
                    parent=parent,
                    docstring=_extract_leading_doc_comment(lines, idx, language),
                )
            )
            class_stack.append((qual, end_line))
            continue

        if language == "typescript":
            if m := _JS_INTERFACE_RE.match(line):
                name = m.group(1)
                end_line = _find_block_end(lines, idx)
                symbols.append(
                    Symbol(
                        name=name,
                        qualified_name=name,
                        kind="interface",
                        language=language,
                        path=rel_path,
                        start_line=line_no,
                        end_line=end_line,
                        signature=sig_text,
                        docstring=_extract_leading_doc_comment(lines, idx, language),
                    )
                )
                continue

            if m := _JS_ENUM_RE.match(line):
                name = m.group(1)
                end_line = _find_block_end(lines, idx)
                symbols.append(
                    Symbol(
                        name=name,
                        qualified_name=name,
                        kind="enum",
                        language=language,
                        path=rel_path,
                        start_line=line_no,
                        end_line=end_line,
                        signature=sig_text,
                        docstring=_extract_leading_doc_comment(lines, idx, language),
                    )
                )
                continue

            if m := _JS_TYPE_RE.match(line):
                name = m.group(1)
                end_line = _find_block_end(lines, idx) if "{" in line else line_no
                symbols.append(
                    Symbol(
                        name=name,
                        qualified_name=name,
                        kind="type",
                        language=language,
                        path=rel_path,
                        start_line=line_no,
                        end_line=end_line,
                        signature=stripped.rstrip(";"),
                        docstring=_extract_leading_doc_comment(lines, idx, language),
                    )
                )
                continue

        if m := _JS_FUNC_RE.match(line):
            name = m.group(1)
            end_line = _find_block_end(lines, idx)
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=name,
                    kind="function",
                    language=language,
                    path=rel_path,
                    start_line=line_no,
                    end_line=end_line,
                    signature=sig_text,
                    docstring=_extract_leading_doc_comment(lines, idx, language),
                )
            )
            continue

        if not class_stack and (m := _JS_ARROW_RE.match(line)):
            name = m.group(1)
            end_line = _find_block_end(lines, idx) if "{" in line else line_no
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=name,
                    kind="function",
                    language=language,
                    path=rel_path,
                    start_line=line_no,
                    end_line=end_line,
                    signature=sig_text,
                    docstring=_extract_leading_doc_comment(lines, idx, language),
                )
            )
            continue

        if class_stack and (m := _JS_METHOD_RE.match(line)):
            name = m.group(1)
            if name in _JS_METHOD_SKIP_NAMES:
                continue
            parent = class_stack[-1][0]
            end_line = _find_block_end(lines, idx)
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=f"{parent}.{name}",
                    kind="method",
                    language=language,
                    path=rel_path,
                    start_line=line_no,
                    end_line=end_line,
                    signature=sig_text,
                    parent=parent,
                    docstring=_extract_leading_doc_comment(lines, idx, language),
                )
            )

    return symbols


# Go regex patterns
_GO_METHOD_RE = re.compile(
    r"^\s*func\s*\(\s*(?:[A-Za-z_]\w*\s+)?\*?([A-Za-z_]\w*)(?:\[[^\]]*\])?\s*\)\s*([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*\("
)
_GO_FUNC_RE = re.compile(r"^\s*func\s+([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*\(")
_GO_TYPE_RE = re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*(struct|interface)\b")
_GO_ALIAS_RE = re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+[^(\s]")


def extract_go_symbols(source: str, rel_path: str) -> list[Symbol]:
    """Extract functions, receiver methods, structs, interfaces, and types from Go source."""
    lines = source.splitlines()
    symbols: list[Symbol] = []

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        line_no = idx + 1
        sig_text = stripped.rstrip("{").strip()

        if m := _GO_METHOD_RE.match(line):
            receiver, name = m.group(1), m.group(2)
            end_line = _find_block_end(lines, idx)
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=f"{receiver}.{name}",
                    kind="method",
                    language="go",
                    path=rel_path,
                    start_line=line_no,
                    end_line=end_line,
                    signature=sig_text,
                    parent=receiver,
                    docstring=_extract_leading_doc_comment(lines, idx, "go"),
                )
            )
            continue

        if m := _GO_FUNC_RE.match(line):
            name = m.group(1)
            end_line = _find_block_end(lines, idx)
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=name,
                    kind="function",
                    language="go",
                    path=rel_path,
                    start_line=line_no,
                    end_line=end_line,
                    signature=sig_text,
                    docstring=_extract_leading_doc_comment(lines, idx, "go"),
                )
            )
            continue

        if m := _GO_TYPE_RE.match(line):
            name, kind = m.group(1), m.group(2)
            end_line = _find_block_end(lines, idx)
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=name,
                    kind=kind,
                    language="go",
                    path=rel_path,
                    start_line=line_no,
                    end_line=end_line,
                    signature=sig_text,
                    docstring=_extract_leading_doc_comment(lines, idx, "go"),
                )
            )
            continue

        if m := _GO_ALIAS_RE.match(line):
            name = m.group(1)
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=name,
                    kind="type",
                    language="go",
                    path=rel_path,
                    start_line=line_no,
                    end_line=line_no,
                    signature=sig_text,
                    docstring=_extract_leading_doc_comment(lines, idx, "go"),
                )
            )

    return symbols


# Rust regex patterns
_RUST_IMPL_RE = re.compile(
    r"^\s*(?:unsafe\s+)?impl(?:<[^>]*>)?\s+(?:[A-Za-z_][\w:<>]*\s+for\s+)?([A-Za-z_][\w]*)"
)
_RUST_TYPE_DEF_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:unsafe\s+)?(struct|enum|trait)\s+([A-Za-z_]\w*)\b"
)
_RUST_FN_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:(?:default|const|async|unsafe)\s+)*(?:extern\s+\"[^\"]*\"\s+)?fn\s+([A-Za-z_]\w*)\b"
)
_RUST_TYPE_ALIAS_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?type\s+([A-Za-z_]\w*)\b")


def extract_rust_symbols(source: str, rel_path: str) -> list[Symbol]:
    """Extract structs, enums, traits, functions, and impl methods from Rust source."""
    lines = source.splitlines()
    symbols: list[Symbol] = []
    impl_stack: list[tuple[str, int]] = []

    for idx, line in enumerate(lines):
        line_no = idx + 1
        while impl_stack and line_no > impl_stack[-1][1]:
            impl_stack.pop()

        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        sig_text = stripped.rstrip("{").strip()

        if m := _RUST_IMPL_RE.match(line):
            target_type = m.group(1)
            end_line = _find_block_end(lines, idx)
            impl_stack.append((target_type, end_line))
            continue

        if m := _RUST_TYPE_DEF_RE.match(line):
            kind, name = m.group(1), m.group(2)
            end_line = _find_block_end(lines, idx) if "{" in line else line_no
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=name,
                    kind=kind,
                    language="rust",
                    path=rel_path,
                    start_line=line_no,
                    end_line=end_line,
                    signature=sig_text,
                    docstring=_extract_leading_doc_comment(lines, idx, "rust"),
                )
            )
            continue

        if m := _RUST_FN_RE.match(line):
            name = m.group(1)
            end_line = _find_block_end(lines, idx)
            parent = impl_stack[-1][0] if impl_stack else None
            kind = "method" if parent else "function"
            qual = f"{parent}::{name}" if parent else name
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=qual,
                    kind=kind,
                    language="rust",
                    path=rel_path,
                    start_line=line_no,
                    end_line=end_line,
                    signature=sig_text,
                    parent=parent,
                    docstring=_extract_leading_doc_comment(lines, idx, "rust"),
                )
            )
            continue

        if not impl_stack and (m := _RUST_TYPE_ALIAS_RE.match(line)):
            name = m.group(1)
            symbols.append(
                Symbol(
                    name=name,
                    qualified_name=name,
                    kind="type",
                    language="rust",
                    path=rel_path,
                    start_line=line_no,
                    end_line=line_no,
                    signature=stripped.rstrip(";"),
                    docstring=_extract_leading_doc_comment(lines, idx, "rust"),
                )
            )

    return symbols


def extract_symbols_from_text(
    source: str,
    rel_path: str,
    language: str,
) -> tuple[list[Symbol], str | None]:
    """Dispatch symbol extraction to the appropriate language parser."""
    if language == "python":
        return extract_python_symbols(source, rel_path)
    if language in ("javascript", "typescript"):
        return extract_js_ts_symbols(source, rel_path, language), None
    if language == "go":
        return extract_go_symbols(source, rel_path), None
    if language == "rust":
        return extract_rust_symbols(source, rel_path), None
    return [], None


def find_symbols(
    sandbox: WorkspaceSandbox,
    *,
    query: str | None = None,
    kind: str | None = None,
    path: str | None = None,
    glob: str | None = None,
    max_results: int = DEFAULT_MAX_SYMBOLS,
    respect_gitignore: bool = True,
    include_hidden: bool = False,
) -> SymbolResult:
    """Index symbols across supported source files in the workspace."""
    if max_results <= 0:
        raise ValueError("max_results must be positive")

    kind_filter = kind.lower().strip() if kind else None
    query_re: re.Pattern[str] | None = None
    if query:
        try:
            query_re = re.compile(query, re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"Invalid symbol query regex {query!r}: {exc}") from exc

    collected: list[Symbol] = []
    parse_errors: list[str] = []
    files_indexed = 0
    truncated = False

    for file_path in walk_workspace_files(
        sandbox,
        path=path,
        glob=glob,
        respect_gitignore=respect_gitignore,
        include_hidden=include_hidden,
    ):
        language = detect_language(file_path)
        if language is None:
            continue

        try:
            source = sandbox.read_text(file_path)
        except (BinaryFileError, FileTooLargeError, OSError):
            continue

        files_indexed += 1
        rel_path = sandbox.to_relative_posix(file_path)
        file_symbols, parse_err = extract_symbols_from_text(source, rel_path, language)
        if parse_err:
            parse_errors.append(parse_err)

        for sym in file_symbols:
            if kind_filter and sym.kind != kind_filter:
                continue
            if query_re and not (query_re.search(sym.name) or query_re.search(sym.qualified_name)):
                continue
            if len(collected) >= max_results:
                truncated = True
                break
            collected.append(sym)

        if truncated:
            break

    return SymbolResult(
        symbols=tuple(collected),
        files_indexed=files_indexed,
        parse_errors=tuple(parse_errors),
        truncated=truncated,
    )
