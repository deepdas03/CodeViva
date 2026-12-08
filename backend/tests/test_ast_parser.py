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


def test_parse_java_go_notebook_and_script_fallback(tmp_path: Path):
    import json

    (tmp_path / "BillingService.java").write_text(
        """
public class BillingService {
    public int computeTax(int amount) {
        if (amount > 100) {
            return applyDiscount(amount);
        }
        return amount;
    }
}
""".lstrip(),
        encoding="utf-8",
    )

    (tmp_path / "worker.go").write_text(
        """
package main

func runJob(jobId string) bool {
    if jobId == "" {
        return false
    }
    return executeTask(jobId)
}
""".lstrip(),
        encoding="utf-8",
    )

    nb = {
        "cells": [
            {
                "cell_type": "code",
                "source": [
                    "def train_model(epochs: int):\n",
                    "    for i in range(epochs):\n",
                    "        step(i)\n",
                ],
            }
        ]
    }
    (tmp_path / "experiment.ipynb").write_text(json.dumps(nb), encoding="utf-8")

    (tmp_path / "script.py").write_text(
        "x = 1\ny = 2\nz = x + y\nprint(z)\n",
        encoding="utf-8",
    )

    symbols = parse_repository(tmp_path)
    by_name = {s.symbol_name: s for s in symbols}

    assert "BillingService" in by_name
    assert "computeTax" in by_name
    assert by_name["computeTax"].language == "java"

    assert "runJob" in by_name
    assert by_name["runJob"].language == "go"

    assert "train_model" in by_name
    assert by_name["train_model"].language == "python"

    assert "script" in by_name
    assert by_name["script"].symbol_type == "module"


def test_parse_html_css_and_inline_script(tmp_path: Path):
    (tmp_path / "index.html").write_text(
        """
<!doctype html>
<html>
  <body>
    <button id="btn">Click</button>
    <script>
      function handleButtonClick(event) {
        if (event) {
          updateBanner("Clicked");
        }
      }
    </script>
  </body>
</html>
""".lstrip(),
        encoding="utf-8",
    )
    (tmp_path / "styles.css").write_text(
        """
.hero {
  display: flex;
  justify-content: center;
  background: #0b0f19;
}
""".lstrip(),
        encoding="utf-8",
    )

    symbols = parse_repository(tmp_path)
    by_name = {s.symbol_name: s for s in symbols}

    assert "handleButtonClick" in by_name
    assert by_name["handleButtonClick"].language == "javascript"
    assert "styles" in by_name
    assert by_name["styles"].language == "css"
    assert by_name["styles"].symbol_type == "module"
