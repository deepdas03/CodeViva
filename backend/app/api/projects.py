from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    CodeSymbolResponse,
    HotspotsResponse,
    ProjectCreatedResponse,
    ProjectCreateRequest,
    ProjectDetailResponse,
)
from app.db.models import CodeSymbol, Project
from app.db.session import get_db
from app.ingestion.repo_cloner import RepoValidationError, parse_github_url
from app.ingestion.worker import enqueue_ingestion

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _to_symbol_response(sym: CodeSymbol) -> CodeSymbolResponse:
    return CodeSymbolResponse(
        id=sym.id,
        file_path=sym.file_path,
        language=sym.language,
        symbol_name=sym.symbol_name,
        qualified_name=sym.qualified_name,
        symbol_type=sym.symbol_type,
        start_line=sym.start_line,
        end_line=sym.end_line,
        parameters=sym.parameters or [],
        docstring=sym.docstring,
        complexity=sym.complexity,
        callers=sym.callers or [],
        callees=sym.callees or [],
        centrality_score=sym.centrality_score,
        hotspot_score=sym.hotspot_score,
        source_code=sym.source_code,
    )


@router.post(
    "",
    response_model=ProjectCreatedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def submit_project(
    payload: ProjectCreateRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> ProjectCreatedResponse:
    """Validate a public GitHub URL, create a project record, and enqueue AST/git ingestion."""
    try:
        owner, repo = parse_github_url(payload.repo_url)
    except RepoValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))

    canonical_url = f"https://github.com/{owner}/{repo}"
    project = Project(
        repo_url=canonical_url,
        repo_name=f"{owner}/{repo}",
        status="pending",
        status_message="Queued for repository ingestion.",
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)

    worker_mode = await enqueue_ingestion(project.id, background_tasks)
    return ProjectCreatedResponse(
        id=project.id,
        repo_url=project.repo_url,
        repo_name=project.repo_name,
        status=project.status,
        worker_mode=worker_mode,
    )


@router.get("", response_model=list[ProjectDetailResponse])
async def list_projects(
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[ProjectDetailResponse]:
    """List recently ingested projects."""
    res = await db.execute(select(Project).order_by(Project.created_at.desc()).limit(limit))
    projects = res.scalars().all()

    items: list[ProjectDetailResponse] = []
    for proj in projects:
        count_res = await db.execute(
            select(func.count(CodeSymbol.id)).where(CodeSymbol.project_id == proj.id)
        )
        sym_count = int(count_res.scalar() or 0)
        items.append(
            ProjectDetailResponse(
                id=proj.id,
                repo_url=proj.repo_url,
                repo_name=proj.repo_name,
                commit_sha=proj.commit_sha,
                status=proj.status,
                status_message=proj.status_message,
                symbol_count=sym_count,
                git_metrics=proj.git_metrics,
                graph_summary=proj.graph_summary,
                created_at=proj.created_at,
                updated_at=proj.updated_at,
            )
        )
    return items


@router.get("/{project_id}", response_model=ProjectDetailResponse)
async def get_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
) -> ProjectDetailResponse:
    """Fetch ingestion status, git metrics, and call-graph summary for a project."""
    res = await db.execute(select(Project).where(Project.id == project_id))
    project = res.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    count_res = await db.execute(
        select(func.count(CodeSymbol.id)).where(CodeSymbol.project_id == project.id)
    )
    sym_count = int(count_res.scalar() or 0)

    return ProjectDetailResponse(
        id=project.id,
        repo_url=project.repo_url,
        repo_name=project.repo_name,
        commit_sha=project.commit_sha,
        status=project.status,
        status_message=project.status_message,
        symbol_count=sym_count,
        git_metrics=project.git_metrics,
        graph_summary=project.graph_summary,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get("/{project_id}/symbols", response_model=list[CodeSymbolResponse])
async def list_project_symbols(
    project_id: str,
    language: str | None = Query(default=None),
    symbol_type: str | None = Query(default=None),
    min_complexity: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> list[CodeSymbolResponse]:
    """List extracted AST symbols ordered by hotspot score."""
    proj_res = await db.execute(select(Project.id).where(Project.id == project_id))
    if proj_res.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    stmt = (
        select(CodeSymbol)
        .where(CodeSymbol.project_id == project_id)
        .where(CodeSymbol.complexity >= min_complexity)
    )
    if language:
        stmt = stmt.where(CodeSymbol.language == language.lower())
    if symbol_type:
        stmt = stmt.where(CodeSymbol.symbol_type == symbol_type.lower())

    stmt = stmt.order_by(CodeSymbol.hotspot_score.desc()).offset(offset).limit(limit)
    res = await db.execute(stmt)
    return [_to_symbol_response(s) for s in res.scalars().all()]


@router.get("/{project_id}/hotspots", response_model=HotspotsResponse)
async def get_project_hotspots(
    project_id: str,
    top_k: int = Query(default=10, ge=1, le=30),
    db: AsyncSession = Depends(get_db),
) -> HotspotsResponse:
    """Return top hotspot symbols, AST STT glossary, and git bulk-drop anomalies for Viva prep."""
    res = await db.execute(select(Project).where(Project.id == project_id))
    project = res.scalar_one_or_none()
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    sym_res = await db.execute(
        select(CodeSymbol)
        .where(CodeSymbol.project_id == project_id)
        .order_by(CodeSymbol.hotspot_score.desc())
        .limit(top_k)
    )
    hotspots = sym_res.scalars().all()

    # Top unique symbol names used to prime STT technical vocabulary in Phase 2
    glossary_res = await db.execute(
        select(CodeSymbol.symbol_name)
        .where(CodeSymbol.project_id == project_id)
        .order_by(CodeSymbol.hotspot_score.desc())
        .limit(60)
    )
    seen: set[str] = set()
    glossary: list[str] = []
    for name in glossary_res.scalars().all():
        if name not in seen and len(name) > 2:
            seen.add(name)
            glossary.append(name)

    bulk_drops = (project.git_metrics or {}).get("single_drop_commits", [])

    return HotspotsResponse(
        project_id=project.id,
        repo_name=project.repo_name,
        stt_glossary=glossary[:40],
        bulk_drop_commits=bulk_drops,
        hotspots=[_to_symbol_response(s) for s in hotspots],
    )
