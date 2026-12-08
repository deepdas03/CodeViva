from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from git import InvalidGitRepositoryError, Repo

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
}

EXTENSION_LANGUAGE_MAP = {
    ".py": "python",
    ".ipynb": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "css",
    ".vue": "vue",
    ".svelte": "svelte",
    ".go": "go",
    ".java": "java",
    ".rs": "rust",
    ".cpp": "cpp",
    ".c": "c",
}

BULK_DROP_LINE_THRESHOLD = 300


def analyze_git_history(repo_path: Path, max_commits: int | None = None) -> dict[str, Any]:
    """Analyze commit cadence, bulk-drop anomalies, file churn, and language breakdown."""
    limit = max_commits or settings.max_commits_to_analyze
    language_counts: Counter[str] = Counter()

    for path in repo_path.rglob("*"):
        if not path.is_file():
            continue
        if any(part in IGNORED_DIRS for part in path.parts):
            continue
        lang = EXTENSION_LANGUAGE_MAP.get(path.suffix.lower())
        if lang:
            language_counts[lang] += 1

    try:
        repo = Repo(str(repo_path))
    except InvalidGitRepositoryError:
        return {
            "commit_count": 0,
            "unique_authors": 0,
            "single_drop_commits": [],
            "single_drop_ratio": 0.0,
            "top_churn_files": [],
            "file_churn_map": {},
            "languages": dict(language_counts),
        }

    commits = []
    try:
        commits = list(repo.iter_commits("HEAD", max_count=limit))
    except Exception:
        commits = []

    authors: set[str] = set()
    bulk_drops: list[dict[str, Any]] = []
    file_churn: dict[str, dict[str, int]] = defaultdict(
        lambda: {"commits": 0, "insertions": 0, "deletions": 0}
    )

    for commit in commits:
        author_id = (commit.author.email or commit.author.name or "unknown").lower()
        authors.add(author_id)

        try:
            stats = commit.stats
            total_insertions = int(stats.total.get("insertions", 0))
            files_map = stats.files or {}
        except Exception:
            total_insertions = 0
            files_map = {}

        if total_insertions >= BULK_DROP_LINE_THRESHOLD:
            bulk_drops.append(
                {
                    "sha": commit.hexsha[:8],
                    "message": (commit.message or "").splitlines()[0][:120],
                    "insertions": total_insertions,
                    "files_changed": len(files_map),
                    "authored_at": commit.committed_datetime.isoformat(),
                }
            )

        for fpath, fstats in files_map.items():
            normalized = fpath.replace("\\", "/")
            entry = file_churn[normalized]
            entry["commits"] += 1
            entry["insertions"] += int(fstats.get("insertions", 0))
            entry["deletions"] += int(fstats.get("deletions", 0))

    commit_count = len(commits)
    single_drop_ratio = round(len(bulk_drops) / commit_count, 3) if commit_count else 0.0

    sorted_churn = sorted(
        (
            {
                "file_path": fpath,
                "commits": data["commits"],
                "insertions": data["insertions"],
                "deletions": data["deletions"],
            }
            for fpath, data in file_churn.items()
        ),
        key=lambda x: (x["commits"], x["insertions"]),
        reverse=True,
    )

    return {
        "commit_count": commit_count,
        "unique_authors": len(authors),
        "first_commit_at": commits[-1].committed_datetime.isoformat() if commits else None,
        "last_commit_at": commits[0].committed_datetime.isoformat() if commits else None,
        "single_drop_commits": bulk_drops[:10],
        "single_drop_ratio": single_drop_ratio,
        "top_churn_files": sorted_churn[:15],
        "file_churn_map": dict(file_churn),
        "languages": dict(language_counts),
    }
