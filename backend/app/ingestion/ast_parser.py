import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import tree_sitter_c as tsc
import tree_sitter_cpp as tscpp
import tree_sitter_go as tsgo
import tree_sitter_java as tsjava
import tree_sitter_javascript as tsjs
import tree_sitter_python as tspython
import tree_sitter_typescript as tstypescript
from radon.complexity import cc_visit
from tree_sitter import Language, Node, Parser

from app.config import settings

IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    ".next",
    ".pytest_cache",
    "migrations",
}

MAX_FILE_BYTES = 200_000

LANGUAGES: dict[str, Language] = {
    "python": Language(tspython.language()),
    "javascript": Language(tsjs.language()),
    "typescript": Language(tstypescript.language_typescript()),
    "tsx": Language(tstypescript.language_tsx()),
    "java": Language(tsjava.language()),
    "go": Language(tsgo.language()),
    "c": Language(tsc.language()),
    "cpp": Language(tscpp.language()),
}

EXT_TO_LANG: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".java": "java",
    ".go": "go",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
}

FALLBACK_CODE_EXTS: dict[str, str] = {
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "css",
    ".sass": "css",
    ".less": "css",
    ".vue": "vue",
    ".svelte": "svelte",
    ".rs": "rust",
    ".kt": "kotlin",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".dart": "dart",
    ".swift": "swift",
    ".sql": "sql",
}

SCRIPT_TAG_RE = re.compile(r"<script\b[^>]*>([\s\S]*?)</script>", re.IGNORECASE)

CLASS_NODE_TYPES = {
    "class_definition",
    "class_declaration",
    "interface_declaration",
    "class_specifier",
    "struct_specifier",
}

FUNC_NODE_TYPES = {
    "function_definition",
    "function_declaration",
    "method_definition",
    "method_declaration",
    "constructor_declaration",
}

BRANCH_NODE_TYPES = {
    "if_statement",
    "elif_clause",
    "for_statement",
    "for_in_statement",
    "for_range_clause",
    "enhanced_for_statement",
    "while_statement",
    "catch_clause",
    "except_clause",
    "conditional_expression",
    "ternary_expression",
    "switch_case",
    "case_clause",
    "boolean_operator",
    "binary_expression",
}


@dataclass
class ParsedSymbol:
    file_path: str
    language: str
    symbol_name: str
    qualified_name: str
    symbol_type: str  # function | method | class | module
    start_line: int
    end_line: int
    parameters: list[str] = field(default_factory=list)
    docstring: str | None = None
    complexity: int = 1
    callees: list[str] = field(default_factory=list)
    source_code: str = ""


def _node_text(node: Node | None, source_bytes: bytes) -> str:
    if node is None:
        return ""
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _extract_python_docstring(body_node: Node | None, source_bytes: bytes) -> str | None:
    if body_node is None or not body_node.children:
        return None
    first = body_node.children[0]
    if first.type == "expression_statement" and first.children:
        expr = first.children[0]
        if expr.type == "string":
            raw = _node_text(expr, source_bytes).strip()
            for quote in ('"""', "'''", '"', "'"):
                if raw.startswith(quote) and raw.endswith(quote) and len(raw) >= 2 * len(quote):
                    return raw[len(quote) : -len(quote)].strip()
            return raw
    return None


def _extract_func_name(node: Node, source_bytes: bytes) -> str:
    name_node = node.child_by_field_name("name")
    if name_node is not None:
        return _node_text(name_node, source_bytes).strip()

    # C / C++ function_definition stores name inside declarator -> function_declarator
    declarator = node.child_by_field_name("declarator")
    while declarator is not None:
        if declarator.type in {"identifier", "field_identifier", "destructor_name"}:
            return _node_text(declarator, source_bytes).strip()
        if declarator.type == "qualified_identifier":
            return _node_text(declarator, source_bytes).strip().split("::")[-1]
        inner = declarator.child_by_field_name("declarator")
        if inner is not None:
            declarator = inner
        else:
            break
    return ""


def _extract_params(params_node: Node | None, source_bytes: bytes) -> list[str]:
    if params_node is None:
        return []
    params: list[str] = []
    param_types = {
        "identifier",
        "typed_parameter",
        "default_parameter",
        "typed_default_parameter",
        "list_splat_parameter",
        "dictionary_splat_parameter",
        "required_parameter",
        "optional_parameter",
        "formal_parameter",
        "parameter_declaration",
    }
    for child in params_node.children:
        if child.type in param_types:
            text = _node_text(child, source_bytes).strip()
            name = text.split(":")[0].split("=")[0].strip().split()[-1].lstrip("*&")
            if name and name not in {"self", "cls", "(", ")", ","}:
                params.append(name)
    return params


def _extract_callees(node: Node, source_bytes: bytes) -> list[str]:
    callees: list[str] = []
    seen: set[str] = set()
    stack = [node]

    while stack:
        curr = stack.pop()
        if curr.type in {"call", "call_expression", "method_invocation"}:
            func_node = curr.child_by_field_name("function") or curr.child_by_field_name("name")
            if func_node is not None:
                raw_name = _node_text(func_node, source_bytes).strip()
                short_name = raw_name.split(".")[-1].split("->")[-1].split("?")[0].strip()
                if short_name and short_name.isidentifier() and short_name not in seen:
                    seen.add(short_name)
                    callees.append(short_name)
        for child in curr.children:
            stack.append(child)

    return callees


def _estimate_ast_complexity(node: Node) -> int:
    complexity = 1
    stack = [node]
    while stack:
        curr = stack.pop()
        if curr.type in BRANCH_NODE_TYPES:
            complexity += 1
        for child in curr.children:
            stack.append(child)
    return complexity


def _python_radon_complexity(source_text: str) -> dict[tuple[str, int], int]:
    scores: dict[tuple[str, int], int] = {}
    try:
        blocks = cc_visit(source_text)
        for block in blocks:
            scores[(block.name, block.lineno)] = int(block.complexity)
    except Exception:
        pass
    return scores


def _extract_notebook_python(raw_bytes: bytes) -> bytes:
    """Extract Python code cells from a Jupyter .ipynb notebook."""
    try:
        nb = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    except Exception:
        return b""

    chunks: list[str] = []
    for idx, cell in enumerate(nb.get("cells", []), start=1):
        if cell.get("cell_type") != "code":
            continue
        source = cell.get("source", [])
        text = "".join(source) if isinstance(source, list) else str(source)
        cleaned = "\n".join(
            line for line in text.splitlines() if not line.lstrip().startswith(("%", "!"))
        )
        if cleaned.strip():
            chunks.append(f"# %% Cell {idx}\n{cleaned}")
    return "\n\n".join(chunks).encode("utf-8")


def _fallback_module_symbol(
    rel_path: str,
    language: str,
    source_text: str,
) -> list[ParsedSymbol]:
    lines = source_text.splitlines()
    non_empty = [line for line in lines if line.strip()]
    if len(non_empty) < 4:
        return []

    preview_lines = lines[:120]
    stem = Path(rel_path).stem or "module"
    return [
        ParsedSymbol(
            file_path=rel_path,
            language=language,
            symbol_name=stem,
            qualified_name=f"{rel_path}::{stem}",
            symbol_type="module",
            start_line=1,
            end_line=len(preview_lines),
            complexity=max(1, min(10, len(non_empty) // 12 + 1)),
            source_code="\n".join(preview_lines),
        )
    ]


def parse_file_symbols(file_path: Path, rel_path: str) -> list[ParsedSymbol]:
    """Parse a single source file (or .ipynb notebook) into structured AST symbols."""
    ext = file_path.suffix.lower()
    normalized_rel = rel_path.replace("\\", "/")

    try:
        raw_bytes = file_path.read_bytes()
    except OSError:
        return []

    if len(raw_bytes) > MAX_FILE_BYTES or not raw_bytes.strip():
        return []

    if ext == ".ipynb":
        lang_key = "python"
        source_bytes = _extract_notebook_python(raw_bytes)
        if not source_bytes.strip():
            return []
    elif ext in EXT_TO_LANG:
        lang_key = EXT_TO_LANG[ext]
        source_bytes = raw_bytes
    elif ext in FALLBACK_CODE_EXTS:
        source_text = raw_bytes.decode("utf-8", errors="replace")
        if ext in {".html", ".htm", ".vue", ".svelte"}:
            inline_scripts = "\n\n".join(
                m.group(1) for m in SCRIPT_TAG_RE.finditer(source_text) if m.group(1).strip()
            )
            if inline_scripts.strip():
                js_bytes = inline_scripts.encode("utf-8")
                js_parser = Parser(LANGUAGES["javascript"])
                js_tree = js_parser.parse(js_bytes)
                js_symbols = _walk_tree_symbols(
                    js_tree.root_node, js_bytes, normalized_rel, "javascript", "javascript", {}
                )
                if js_symbols:
                    return js_symbols
        return _fallback_module_symbol(normalized_rel, FALLBACK_CODE_EXTS[ext], source_text)
    else:
        return []

    if lang_key not in LANGUAGES:
        return []

    source_text = source_bytes.decode("utf-8", errors="replace")
    parser = Parser(LANGUAGES[lang_key])
    tree = parser.parse(source_bytes)
    radon_scores = _python_radon_complexity(source_text) if lang_key == "python" else {}

    display_lang = "typescript" if lang_key == "tsx" else lang_key
    symbols = _walk_tree_symbols(
        tree.root_node, source_bytes, normalized_rel, lang_key, display_lang, radon_scores
    )

    if not symbols:
        return _fallback_module_symbol(normalized_rel, display_lang, source_text)

    return symbols


def _walk_tree_symbols(
    root_node: Node,
    source_bytes: bytes,
    normalized_rel: str,
    lang_key: str,
    display_lang: str,
    radon_scores: dict[tuple[str, int], int],
) -> list[ParsedSymbol]:
    """Walk a Tree-sitter syntax tree and collect class, function, and method symbols."""
    symbols: list[ParsedSymbol] = []

    def walk(node: Node, class_stack: list[str]) -> None:
        if node.type in CLASS_NODE_TYPES:
            name_node = node.child_by_field_name("name")
            class_name = _node_text(name_node, source_bytes).strip() or "AnonymousClass"
            start_line = node.start_point[0] + 1
            end_line = node.end_point[0] + 1
            body_node = node.child_by_field_name("body")
            docstring = (
                _extract_python_docstring(body_node, source_bytes)
                if lang_key == "python"
                else None
            )
            symbols.append(
                ParsedSymbol(
                    file_path=normalized_rel,
                    language=display_lang,
                    symbol_name=class_name,
                    qualified_name=f"{normalized_rel}::{class_name}",
                    symbol_type="class",
                    start_line=start_line,
                    end_line=end_line,
                    docstring=docstring,
                    complexity=radon_scores.get((class_name, start_line), 1),
                    callees=[],
                    source_code=_node_text(node, source_bytes),
                )
            )
            if body_node is not None:
                for child in body_node.children:
                    walk(child, [*class_stack, class_name])
            return

        if node.type in FUNC_NODE_TYPES:
            func_name = _extract_func_name(node, source_bytes)
            if func_name:
                start_line = node.start_point[0] + 1
                end_line = node.end_point[0] + 1
                params_node = node.child_by_field_name("parameters")
                body_node = node.child_by_field_name("body")
                is_method = bool(
                    class_stack
                    or node.type in {"method_definition", "method_declaration"}
                )
                symbol_type = "method" if is_method else "function"
                prefix = f"{'.'.join(class_stack)}." if class_stack else ""
                qualified = f"{normalized_rel}::{prefix}{func_name}"
                docstring = (
                    _extract_python_docstring(body_node, source_bytes)
                    if lang_key == "python"
                    else None
                )
                complexity = radon_scores.get(
                    (func_name, start_line), _estimate_ast_complexity(node)
                )
                symbols.append(
                    ParsedSymbol(
                        file_path=normalized_rel,
                        language=display_lang,
                        symbol_name=func_name,
                        qualified_name=qualified,
                        symbol_type=symbol_type,
                        start_line=start_line,
                        end_line=end_line,
                        parameters=_extract_params(params_node, source_bytes),
                        docstring=docstring,
                        complexity=complexity,
                        callees=_extract_callees(node, source_bytes),
                        source_code=_node_text(node, source_bytes),
                    )
                )
            return

        if node.type == "lexical_declaration":
            for child in node.children:
                if child.type == "variable_declarator":
                    var_name_node = child.child_by_field_name("name")
                    val_node = child.child_by_field_name("value")
                    if (
                        var_name_node
                        and val_node
                        and val_node.type in {"arrow_function", "function_expression"}
                    ):
                        func_name = _node_text(var_name_node, source_bytes).strip()
                        if func_name:
                            start_line = node.start_point[0] + 1
                            end_line = node.end_point[0] + 1
                            params_node = val_node.child_by_field_name("parameters")
                            symbols.append(
                                ParsedSymbol(
                                    file_path=normalized_rel,
                                    language=display_lang,
                                    symbol_name=func_name,
                                    qualified_name=f"{normalized_rel}::{func_name}",
                                    symbol_type="function",
                                    start_line=start_line,
                                    end_line=end_line,
                                    parameters=_extract_params(params_node, source_bytes),
                                    complexity=_estimate_ast_complexity(val_node),
                                    callees=_extract_callees(val_node, source_bytes),
                                    source_code=_node_text(node, source_bytes),
                                )
                            )
            return

        for child in node.children:
            walk(child, class_stack)

    walk(root_node, [])
    return symbols


def parse_repository(repo_path: Path, max_files: int | None = None) -> list[ParsedSymbol]:
    """Walk a repository and parse supported source files up to max_files."""
    limit = max_files or settings.max_files_to_parse
    all_symbols: list[ParsedSymbol] = []
    files_parsed = 0

    for path in sorted(repo_path.rglob("*")):
        if files_parsed >= limit:
            break
        if not path.is_file():
            continue
        if any(part in IGNORED_DIRS for part in path.parts):
            continue
        ext = path.suffix.lower()
        if ext not in EXT_TO_LANG and ext not in FALLBACK_CODE_EXTS and ext != ".ipynb":
            continue

        rel_path = str(path.relative_to(repo_path))
        file_symbols = parse_file_symbols(path, rel_path)
        all_symbols.extend(file_symbols)
        files_parsed += 1

    return all_symbols
