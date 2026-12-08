import re
import time

import httpx
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.config import settings

router = APIRouter(prefix="/api/github", tags=["github"])

PROFILE_CACHE_TTL_SECONDS = 300
_profile_repo_cache: dict[tuple[str, bool], tuple[float, list["GitHubRepoSummary"]]] = {}

PROFILE_RE = re.compile(
    r"^(?:https?://github\.com/)?(?P<username>[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?)/?$"
)


class GitHubRepoSummary(BaseModel):
    name: str
    full_name: str
    html_url: str
    description: str | None
    language: str | None
    stargazers_count: int
    size_kb: int
    default_branch: str
    is_fork: bool
    is_private: bool
    updated_at: str


class GitHubTokenReposRequest(BaseModel):
    github_token: str = Field(..., min_length=10)
    include_forks: bool = False


def extract_github_username(profile_input: str) -> str:
    cleaned = profile_input.strip()
    match = PROFILE_RE.match(cleaned)
    if not match:
        raise ValueError(
            "Enter a valid GitHub username or profile URL (e.g. 'tiangolo' or 'https://github.com/tiangolo')."
        )
    return match.group("username")


def _normalize_repos(
    raw_items: list[dict],
    include_forks: bool,
) -> list[GitHubRepoSummary]:
    repos: list[GitHubRepoSummary] = []
    for item in raw_items:
        is_fork = bool(item.get("fork", False))
        if is_fork and not include_forks:
            continue
        repos.append(
            GitHubRepoSummary(
                name=item["name"],
                full_name=item["full_name"],
                html_url=item["html_url"],
                description=item.get("description"),
                language=item.get("language"),
                stargazers_count=int(item.get("stargazers_count", 0)),
                size_kb=int(item.get("size", 0)),
                default_branch=item.get("default_branch", "main"),
                is_fork=is_fork,
                is_private=bool(item.get("private", False)),
                updated_at=item.get("updated_at", ""),
            )
        )
    return repos


async def _fetch_github_json(
    url: str,
    params: dict[str, str | int],
    headers: dict[str, str],
) -> tuple[int, list[dict]]:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(url, params=params, headers=headers)
    data = resp.json() if resp.status_code < 400 else []
    return resp.status_code, data


@router.get("/repos", response_model=list[GitHubRepoSummary])
async def list_public_profile_repos(
    profile: str = Query(..., min_length=1, description="GitHub username or profile URL"),
    include_forks: bool = Query(default=False),
) -> list[GitHubRepoSummary]:
    """Fetch public repositories for a GitHub profile so the user can pick one in a popup."""
    try:
        username = extract_github_username(profile)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )

    cache_key = (username.lower(), include_forks)
    now = time.monotonic()
    cached = _profile_repo_cache.get(cache_key)
    if cached and (now - cached[0]) < PROFILE_CACHE_TTL_SECONDS:
        return cached[1]

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "CodeViva-App",
    }
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"

    url = f"https://api.github.com/users/{username}/repos"
    params = {"sort": "updated", "per_page": 60, "type": "owner"}

    status_code, raw_data = await _fetch_github_json(url, params, headers)

    if status_code == 404:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"GitHub profile '{username}' not found.",
        )
    if status_code in {403, 429}:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="GitHub API rate limit reached. Try again later or connect with a GitHub token.",
        )
    if status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to fetch repositories from GitHub.",
        )

    normalized = _normalize_repos(raw_data, include_forks=include_forks)
    _profile_repo_cache[cache_key] = (now, normalized)
    return normalized


@router.post("/my-repos", response_model=list[GitHubRepoSummary])
async def list_authenticated_user_repos(
    payload: GitHubTokenReposRequest,
) -> list[GitHubRepoSummary]:
    """Fetch repositories for an authenticated user via a supplied GitHub PAT (not stored)."""
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {payload.github_token.strip()}",
        "User-Agent": "CodeViva-App",
    }
    params = {"sort": "updated", "per_page": 60, "affiliation": "owner,collaborator"}

    status_code, raw_data = await _fetch_github_json(
        "https://api.github.com/user/repos", params, headers
    )

    if status_code == 401:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired GitHub token.",
        )
    if status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to fetch authenticated repositories from GitHub.",
        )

    # Only return public repos for cloning in Phase 1 unless private cloning is added later
    public_only = [item for item in raw_data if not item.get("private", False)]
    return _normalize_repos(public_only, include_forks=payload.include_forks)
