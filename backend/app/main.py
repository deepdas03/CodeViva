from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.github import router as github_router
from app.api.projects import router as projects_router
from app.api.sessions import router as sessions_router
from app.api.ws_viva import router as ws_viva_router
from app.config import settings
from app.db.session import get_db, init_db
from app.middleware.rate_limit import RateLimitMiddleware


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    description="AI Oral-Defense & Code Comprehension Engine — Phase 1 & 2 API",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(github_router)
app.include_router(projects_router)
app.include_router(sessions_router)
app.include_router(ws_viva_router)


@app.get("/health", tags=["system"])
async def health_check(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    """Verify API and database connectivity."""
    await db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "database": "postgresql" if settings.is_postgres else "sqlite",
        "worker_mode": "arq-redis" if settings.use_redis_worker else "in-process",
    }
