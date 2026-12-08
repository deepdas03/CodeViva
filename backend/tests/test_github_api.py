from unittest.mock import AsyncMock, patch

from app.api.github import extract_github_username


def test_extract_github_username():
    assert extract_github_username("tiangolo") == "tiangolo"
    assert extract_github_username("https://github.com/alex-dev/") == "alex-dev"


async def test_list_public_profile_repos(async_client):
    sample_items = [
        {
            "name": "fastapi-payments-api",
            "full_name": "alexdev/fastapi-payments-api",
            "html_url": "https://github.com/alexdev/fastapi-payments-api",
            "description": "Async payments service",
            "language": "Python",
            "stargazers_count": 42,
            "size": 1200,
            "default_branch": "main",
            "fork": False,
            "private": False,
            "updated_at": "2026-11-20T10:00:00Z",
        },
        {
            "name": "forked-demo",
            "full_name": "alexdev/forked-demo",
            "html_url": "https://github.com/alexdev/forked-demo",
            "description": "Forked repo",
            "language": "JavaScript",
            "stargazers_count": 1,
            "size": 200,
            "default_branch": "main",
            "fork": True,
            "private": False,
            "updated_at": "2026-10-10T10:00:00Z",
        },
    ]

    with patch(
        "app.api.github._fetch_github_json",
        AsyncMock(return_value=(200, sample_items)),
    ):
        resp = await async_client.get(
            "/api/github/repos",
            params={"profile": "https://github.com/alexdev"},
        )

    assert resp.status_code == 200
    repos = resp.json()
    assert len(repos) == 1
    assert repos[0]["full_name"] == "alexdev/fastapi-payments-api"
    assert repos[0]["language"] == "Python"
    assert repos[0]["is_fork"] is False


async def test_list_public_profile_repos_invalid_username(async_client):
    resp = await async_client.get(
        "/api/github/repos",
        params={"profile": "https://evil.com/not-github"},
    )
    assert resp.status_code == 422
