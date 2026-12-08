from pathlib import Path

from app.ingestion.ast_parser import parse_file_symbols, parse_repository


def test_parse_python_symbols(tmp_path: Path):
    py_file = tmp_path / "auth.py"
    py_file.write_text(
        '''
class TokenManager:
    """Handles token issuance."""

    def refresh_token(self, token: str, strict: bool = True):
        """Rotate refresh token safely."""
        if not token:
            return None
        if strict and validate_signature(token):
            return issue_new_token(token)
        return None


def validate_signature(token: str) -> bool:
    return len(token) > 10
'''.lstrip(),
        encoding="utf-8",
    )

    symbols = parse_file_symbols(py_file, "auth.py")
    by_name = {s.symbol_name: s for s in symbols}

    assert "TokenManager" in by_name
    assert by_name["TokenManager"].symbol_type == "class"
    assert by_name["TokenManager"].docstring == "Handles token issuance."

    assert "refresh_token" in by_name
    refresh = by_name["refresh_token"]
    assert refresh.symbol_type == "method"
    assert refresh.qualified_name == "auth.py::TokenManager.refresh_token"
    assert refresh.parameters == ["token", "strict"]
    assert refresh.docstring == "Rotate refresh token safely."
    assert refresh.complexity >= 3
    assert "validate_signature" in refresh.callees
    assert "issue_new_token" in refresh.callees
    assert refresh.start_line < refresh.end_line


def test_parse_typescript_and_ignored_dirs(tmp_path: Path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    ts_file = src_dir / "service.ts"
    ts_file.write_text(
        """
export function processOrder(orderId: string, retry: boolean) {
    if (retry) {
        return fetchOrder(orderId);
    }
    return null;
}

const fetchOrder = (id: string) => {
    return dbLookup(id);
};
""".lstrip(),
        encoding="utf-8",
    )

    ignored = tmp_path / "node_modules" / "pkg"
    ignored.mkdir(parents=True)
    (ignored / "index.js").write_text("function shouldSkip() { return 1; }", encoding="utf-8")

    symbols = parse_repository(tmp_path)
    names = {s.symbol_name for s in symbols}

    assert "processOrder" in names
    assert "fetchOrder" in names
    assert "shouldSkip" not in names

    process_sym = next(s for s in symbols if s.symbol_name == "processOrder")
    assert process_sym.language == "typescript"
    assert "fetchOrder" in process_sym.callees
