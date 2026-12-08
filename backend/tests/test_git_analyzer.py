import subprocess
from pathlib import Path

from app.ingestion.git_analyzer import analyze_git_history


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def test_analyze_git_history_detects_bulk_drop(tmp_path: Path):
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "student@example.com")
    _git(repo, "config", "user.name", "Student Dev")

    # Small normal commit
    main_py = repo / "main.py"
    main_py.write_text("def hello():\n    return 'hi'\n", encoding="utf-8")
    _git(repo, "add", "main.py")
    _git(repo, "commit", "-m", "Initial small commit")

    # Large >300-line single-commit drop
    big_py = repo / "bulk_module.py"
    lines = [f"def fn_{i}():\n    return {i}\n" for i in range(180)]
    big_py.write_text("\n".join(lines), encoding="utf-8")
    _git(repo, "add", "bulk_module.py")
    _git(repo, "commit", "-m", "Dump whole module")

    metrics = analyze_git_history(repo)

    assert metrics["commit_count"] == 2
    assert metrics["unique_authors"] == 1
    assert len(metrics["single_drop_commits"]) == 1
    assert metrics["single_drop_commits"][0]["message"] == "Dump whole module"
    assert metrics["single_drop_ratio"] == 0.5
    assert metrics["languages"]["python"] == 2
    assert "bulk_module.py" in metrics["file_churn_map"]
