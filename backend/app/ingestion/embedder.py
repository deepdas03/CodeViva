import logging

import httpx

from app.config import settings
from app.ingestion.ast_parser import ParsedSymbol

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 768
MAX_CHARS_PER_SYMBOL = 2500


def _format_symbol_text(sym: ParsedSymbol) -> str:
    doc = f"\nDocstring: {sym.docstring}" if sym.docstring else ""
    params = ", ".join(sym.parameters)
    snippet = sym.source_code[:MAX_CHARS_PER_SYMBOL]
    return (
        f"File: {sym.file_path}\n"
        f"Symbol: {sym.qualified_name} ({sym.symbol_type})\n"
        f"Parameters: ({params}){doc}\n"
        f"Code:\n{snippet}"
    )


async def _embed_with_gemini(texts: list[str]) -> list[list[float] | None]:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-embedding-001:batchEmbedContents?key={settings.gemini_api_key}"
    )
    results: list[list[float] | None] = []
    batch_size = 50
    async with httpx.AsyncClient(timeout=30.0) as client:
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            requests_payload = [
                {
                    "model": "models/gemini-embedding-001",
                    "content": {"parts": [{"text": t}]},
                    "outputDimensionality": EMBEDDING_DIM,
                }
                for t in batch
            ]
            resp = await client.post(url, json={"requests": requests_payload})
            resp.raise_for_status()
            data = resp.json()
            for item in data.get("embeddings", []):
                results.append(item.get("values"))
    return results


async def _embed_with_openai(texts: list[str]) -> list[list[float] | None]:
    url = "https://api.openai.com/v1/embeddings"
    headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
    results: list[list[float] | None] = []
    batch_size = 50
    async with httpx.AsyncClient(timeout=30.0) as client:
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            resp = await client.post(
                url,
                headers=headers,
                json={
                    "model": "text-embedding-3-small",
                    "input": batch,
                    "dimensions": EMBEDDING_DIM,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            for item in data.get("data", []):
                results.append(item.get("embedding"))
    return results


async def generate_symbol_embeddings(symbols: list[ParsedSymbol]) -> list[list[float] | None]:
    """Generate 768-dim embeddings for parsed symbols when an API key is configured."""
    if not symbols:
        return []

    texts = [_format_symbol_text(s) for s in symbols]

    if settings.gemini_api_key:
        try:
            return await _embed_with_gemini(texts)
        except Exception as exc:
            logger.warning("Gemini embedding failed, skipping embeddings: %s", exc)

    if settings.openai_api_key:
        try:
            return await _embed_with_openai(texts)
        except Exception as exc:
            logger.warning("OpenAI embedding failed, skipping embeddings: %s", exc)

    return [None] * len(symbols)
