import logging
from typing import Any

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import BackgroundTasks

from app.config import settings
from app.ingestion.pipeline import run_ingestion_pipeline

logger = logging.getLogger(__name__)


async def ingest_project_task(ctx: dict[str, Any], project_id: str) -> None:
    """ARQ worker entrypoint for repository ingestion."""
    await run_ingestion_pipeline(project_id)


async def enqueue_ingestion(project_id: str, background_tasks: BackgroundTasks) -> str:
    """Enqueue ingestion via ARQ/Redis when enabled, or fall back to in-process asyncio."""
    if settings.use_redis_worker:
        try:
            pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
            try:
                await pool.enqueue_job("ingest_project_task", project_id)
                return "arq-redis"
            finally:
                await pool.aclose()
        except Exception as exc:
            logger.warning("Redis ARQ unavailable (%s); falling back to in-process task.", exc)

    background_tasks.add_task(run_ingestion_pipeline, project_id)
    return "in-process"


class WorkerSettings:
    """ARQ Worker configuration (`arq app.ingestion.worker.WorkerSettings`)."""

    functions = [ingest_project_task]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    max_jobs = 4
    job_timeout = 180
