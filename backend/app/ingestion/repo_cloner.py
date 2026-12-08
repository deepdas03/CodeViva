import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.config import settings

GITHUB_REPO_RE = re.compile(
    r"^https://github\.com/(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


class RepoValidationError(ValueError):
    """Raised when a submitted repository URL is invalid or unsafe."""


class RepoCloneError(RuntimeError):
    """Raised when cloning a repository fails or violates size/timeout limits."""


@dataclass(frozen=True)
class ClonedRepo:
    repo_name: str
    local_path: Path
    commit_sha: str


def parse_github_url(repo_url: str) -> tuple[str, str]:
    """Validate and extract (owner, repo) from an HTTPS GitHub URL."""
    cleaned = repo_url.strip()
    match = GITHUB_REPO_RE.match(cleaned)
    if not match:
        raise RepoValidationError(
            "Only public HTTPS GitHub URLs (https://github.com/owner/repo) are supported."
        )
    owner = match.group("owner")
    repo = match.group("repo")
    if ".." in owner or ".." in repo:
        raise RepoValidationError("Invalid repository path segments.")
    return owner, repo


def _directory_size_mb(path: Path) -> float:
    total_bytes = 0
    for root, dirs, files in os.walk(path):
        if ".git" in dirs:
            dirs.remove(".git")
        for fname in files:
            fpath = Path(root) / fname
            try:
                total_bytes += fpath.stat().st_size
            except OSError:
                continue
    return total_bytes / (1024 * 1024)


def clone_github_repo(repo_url: str, project_id: str) -> ClonedRepo:
    """Safely clone a public GitHub repository into a temporary workspace directory."""
    owner, repo = parse_github_url(repo_url)
    repo_name = f"{owner}/{repo}"
    canonical_url = f"https://github.com/{owner}/{repo}.git"

    base_dir = settings.clone_base_dir.resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    target_dir = base_dir / project_id

    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"

    cmd = [
        "git",
        "clone",
        "--depth",
        str(settings.max_commits_to_analyze),
        "--single-branch",
        canonical_url,
        str(target_dir),
    ]

    try:
        result = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=settings.clone_timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(target_dir, ignore_errors=True)
        raise RepoCloneError(
            f"Repository clone timed out after {settings.clone_timeout_seconds}s."
        ) from exc

    if result.returncode != 0:
        shutil.rmtree(target_dir, ignore_errors=True)
        err = (result.stderr or result.stdout or "Unknown git clone error").strip()
        raise RepoCloneError(f"Failed to clone repository: {err[:300]}")

    size_mb = _directory_size_mb(target_dir)
    if size_mb > settings.max_repo_size_mb:
        shutil.rmtree(target_dir, ignore_errors=True)
        raise RepoCloneError(
            f"Repository size ({size_mb:.1f} MB) exceeds limit ({settings.max_repo_size_mb} MB)."
        )

    sha_res = subprocess.run(
        ["git", "-C", str(target_dir), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    commit_sha = sha_res.stdout.strip() if sha_res.returncode == 0 else "unknown"

    return ClonedRepo(repo_name=repo_name, local_path=target_dir, commit_sha=commit_sha)


def cleanup_repo(local_path: Path) -> None:
    """Remove cloned repository directory safely."""
    if local_path.exists():
        shutil.rmtree(local_path, ignore_errors=True)
