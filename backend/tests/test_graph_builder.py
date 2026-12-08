from app.ingestion.ast_parser import ParsedSymbol
from app.ingestion.graph_builder import build_call_graph


def test_build_call_graph_and_hotspots():
    symbols = [
        ParsedSymbol(
            file_path="routes.py",
            language="python",
            symbol_name="login_route",
            qualified_name="routes.py::login_route",
            symbol_type="function",
            start_line=1,
            end_line=10,
            complexity=2,
            callees=["verify_password", "issue_jwt"],
            source_code="def login_route(): ...",
        ),
        ParsedSymbol(
            file_path="auth.py",
            language="python",
            symbol_name="verify_password",
            qualified_name="auth.py::verify_password",
            symbol_type="function",
            start_line=1,
            end_line=20,
            complexity=6,
            callees=["hash_secret"],
            source_code="def verify_password(): ...",
        ),
        ParsedSymbol(
            file_path="auth.py",
            language="python",
            symbol_name="issue_jwt",
            qualified_name="auth.py::issue_jwt",
            symbol_type="function",
            start_line=22,
            end_line=35,
            complexity=3,
            callees=[],
            source_code="def issue_jwt(): ...",
        ),
        ParsedSymbol(
            file_path="auth.py",
            language="python",
            symbol_name="hash_secret",
            qualified_name="auth.py::hash_secret",
            symbol_type="function",
            start_line=37,
            end_line=45,
            complexity=2,
            callees=[],
            source_code="def hash_secret(): ...",
        ),
    ]

    churn = {
        "auth.py": {"commits": 8, "insertions": 140, "deletions": 20},
        "routes.py": {"commits": 2, "insertions": 30, "deletions": 5},
    }

    result = build_call_graph(symbols, file_churn_map=churn)

    assert result.summary["node_count"] == 4
    assert result.summary["edge_count"] == 3
    assert "routes.py::login_route" in result.summary["entry_points"]

    by_qname = {n.symbol.qualified_name: n for n in result.nodes}
    assert by_qname["auth.py::verify_password"].callers == ["routes.py::login_route"]
    assert by_qname["auth.py::verify_password"].resolved_callees == ["auth.py::hash_secret"]
    # High complexity + churn + connectivity should push verify_password to the top hotspot
    assert result.nodes[0].symbol.qualified_name == "auth.py::verify_password"
