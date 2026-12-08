from unittest.mock import patch

from app.config import settings
from app.middleware.rate_limit import rate_limiter


async def test_rate_limiter_enforces_limit_and_returns_retry_after(
    async_client,
    monkeypatch,
):
    await rate_limiter.reset()
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_ingest_per_hour", 2)

    with patch("app.api.projects.enqueue_ingestion", return_value="in-process"):
        r1 = await async_client.post(
            "/api/projects",
            json={"repo_url": "https://github.com/demo/one"},
        )
        r2 = await async_client.post(
            "/api/projects",
            json={"repo_url": "https://github.com/demo/two"},
        )
        r3 = await async_client.post(
            "/api/projects",
            json={"repo_url": "https://github.com/demo/three"},
        )

    assert r1.status_code == 202
    assert r2.status_code == 202
    assert r3.status_code == 429
    assert int(r3.headers["Retry-After"]) >= 1
    assert "Rate limit exceeded" in r3.json()["detail"]
    await rate_limiter.reset()
