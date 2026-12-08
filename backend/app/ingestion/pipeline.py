import asyncio
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CodeSymbol, Project
from app.db.session import async_session_factory
from app.ingestion.ast_parser import parse_repository
from app.ingestion.embedder import generate_symbol_embeddings
from app.ingestion.git_analyzer import analyze_git_history
from app.ingestion.graph_builder import build_call_graph
from app.ingestion.repo_cloner import cleanup_repo, clone_github_repo

logger = logging.getLogger(__name__)


async def _update_status(
    db: AsyncSession,
    project: Project,
    status: str,
    message: str | None = None,
) -> None:
    project.status = status
    project.status_message = message
    await db.commit()


async def ingest_local_directory(
    db: AsyncSession,
    project: Project,
    repo_path: Path,
    commit_sha: str | None = None,
) -> dict[str, Any]:
    """Analyze a local repository directory and persist symbols, git metrics, and graph summary."""
    if commit_sha:
        project.commit_sha = commit_sha

    await _update_status(db, project, "analyzing_git", "Analyzing git commit history and churn...")
    git_metrics = await asyncio.to_thread(analyze_git_history, repo_path)

    await _update_status(db, project, "parsing_ast", "Parsing source ASTs with tree-sitter...")
    symbols = await asyncio.to_thread(parse_repository, repo_path)

    await _update_status(
        db, project, "building_graph", "Building call graph and hotspot ranking..."
    )
    graph_result = await asyncio.to_thread(
        build_call_graph,
        symbols,
        git_metrics.get("file_churn_map", {}),
    )

    embeddings = await generate_symbol_embeddings([n.symbol for n in graph_result.nodes])

    await _update_status(db, project, "storing_symbols", "Saving parsed symbols to database...")
    await db.execute(delete(CodeSymbol).where(CodeSymbol.project_id == project.id))

    db_symbols: list[CodeSymbol] = []
    for node, emb in zip(graph_result.nodes, embeddings):
        sym = node.symbol
        db_symbols.append(
            CodeSymbol(
                project_id=project.id,
                file_path=sym.file_path,
                language=sym.language,
                symbol_name=sym.symbol_name,
                qualified_name=sym.qualified_name,
                symbol_type=sym.symbol_type,
                start_line=sym.start_line,
                end_line=sym.end_line,
                parameters=sym.parameters,
                docstring=sym.docstring,
                complexity=sym.complexity,
                callers=node.callers,
                callees=node.resolved_callees,
                centrality_score=node.centrality_score,
                hotspot_score=node.hotspot_score,
                source_code=sym.source_code,
                embedding=emb,
            )
        )

    db.add_all(db_symbols)

    # Strip large raw file_churn_map from persisted JSON summary to keep payload lean
    persisted_git_metrics = {
        k: v for k, v in git_metrics.items() if k != "file_churn_map"
    }
    project.git_metrics = persisted_git_metrics
    project.graph_summary = graph_result.summary
    project.status = "ready"
    node_count = graph_result.summary["node_count"]
    project.status_message = f"Indexed {len(db_symbols)} symbols across {node_count} nodes."
    await db.commit()

    return {
        "project_id": project.id,
        "symbol_count": len(db_symbols),
        "graph_summary": graph_result.summary,
    }


async def run_ingestion_pipeline(project_id: str) -> None:
    """Full end-to-end ingestion job: clone GitHub repo, analyze, persist, and clean up."""
    cloned_path: Path | None = None
    async with async_session_factory() as db:
        result = await db.execute(select(Project).where(Project.id == project_id))
        project = result.scalar_one_or_none()
        if project is None:
            logger.error("Project %s not found for ingestion.", project_id)
            return

        try:
            await _update_status(db, project, "cloning", f"Cloning {project.repo_url}...")
            cloned = await asyncio.to_thread(clone_github_repo, project.repo_url, project.id)
            cloned_path = cloned.local_path
            project.repo_name = cloned.repo_name
            await ingest_local_directory(
                db, project, cloned.local_path, commit_sha=cloned.commit_sha
            )
        except Exception as exc:
            logger.exception("Ingestion failed for project %s", project_id)
            await _update_status(db, project, "failed", str(exc)[:500])
        finally:
            if cloned_path is not None:
                await asyncio.to_thread(cleanup_repo, cloned_path)
