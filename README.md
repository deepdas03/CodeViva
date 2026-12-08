# CodeViva — AI Oral-Defense & Code Comprehension Engine

**CodeViva** analyzes any public GitHub repository using `tree-sitter` AST parsing, Git commit history, and `NetworkX` call graphs—then conducts a voice or text oral defense grounded in exact files and line numbers, complete with a **Motion Clock Pass %** scorecard and **model solutions** for missed answers.

## Architecture (Phase 1 — Ingestion & AST Brain)

```text
POST /api/projects (GitHub URL)
       │
       ▼
[ARQ Redis Worker / In-Process Async Fallback]
       ├── 1. Safe Git Clone (size, depth, timeout & URL guardrails)
       ├── 2. Git History Analyzer (commit cadence, bulk-drop detection, file churn)
       ├── 3. Tree-sitter Multi-Lang AST Parser (Python, JS, TS/TSX + Radon complexity)
       ├── 4. NetworkX Call Graph & Hotspot Scorer (centrality + complexity + churn)
       └── 5. Optional 768-dim Embeddings -> PostgreSQL (pgvector) / SQLite
```

## Quick Start (Local — Zero Docker Needed)

### 1. Start the Backend (FastAPI)

```powershell
cd E:\Code\codeviva\backend
.venv\Scripts\activate
uvicorn app.main:app --reload
```

### 2. Start the Frontend (React + Vite)

```powershell
cd E:\Code\codeviva\frontend
npm.cmd run dev
```

Open **http://localhost:5173** for the web UI (or **http://127.0.0.1:8000/docs** for Swagger API docs).

### Run With Docker (PostgreSQL + `pgvector` + Redis + ARQ Worker)

```bash
cp .env.example .env
docker compose up --build
```

## Phase 1 API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | DB & worker-mode health check |
| `POST` | `/api/projects` | Submit a public GitHub URL for async ingestion |
| `GET` | `/api/projects` | List ingested projects |
| `GET` | `/api/projects/{id}` | Ingestion status, git metrics, and call-graph summary |
| `GET` | `/api/projects/{id}/symbols` | Filterable AST symbols ranked by hotspot score |
| `GET` | `/api/projects/{id}/hotspots` | Top viva targets, AST STT glossary, and bulk-drop commits |

## Phase 2 API Endpoints (Viva Engine & Voice)

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/sessions` | Start a `voice` or `text` oral-defense session |
| `GET` | `/api/sessions/{id}` | Fetch active question, code lines, and AST STT glossary |
| `POST` | `/api/sessions/{id}/answer` | Submit a text response and advance the adaptive FSM |
| `POST` | `/api/sessions/{id}/answer-audio` | Upload voice audio -> AST-primed STT -> FSM grading |
| `POST` | `/api/sessions/{id}/turns/{turn_id}/retry` | Retry a specific missed/partial question |
| `GET` | `/api/sessions/{id}/report` | Motion Clock Pass % scorecard + wrong-answer solutions |
| `GET` | `/api/audio/{session_id}/{filename}` | Stream synthesized `edge-tts` examiner question audio |
| `WS` | `/ws/viva/{session_id}` | Real-time text & base64-audio viva defense socket |

## Phase 3 GitHub Profile Integration Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/github/repos` | Fetch public repositories for a GitHub username/profile URL |
| `POST` | `/api/github/my-repos` | Fetch authenticated user repositories via optional GitHub PAT |

## Production Guardrails & Benchmark (Phase 4)

- **Rate Limiting:** Per-IP sliding-window middleware (`RateLimitMiddleware`) protects ingestion (`12/hr`), viva/voice (`60/hr`), and GitHub profile lookups (`60/hr`) with `429` + `Retry-After`.
- **Clone & Path Safety:** Strict HTTPS GitHub URL validation, clone timeout (`45s`), max repo size (`50 MB`), file cap (`250`), and path-traversal checks on audio serving.

### Measured Offline Benchmark (`python -m evals.benchmark_viva`)
- **Ingestion Throughput:** 8 AST symbols + 5 call-graph edges indexed in **77.7 ms**
- **Anti-Shallow-Copy Separation (Strict 70% Threshold):**

| Persona | Score % | Passed | Follow-Ups Triggered |
| :--- | ---: | :---: | ---: |
| `true_author` | 70.7% | `True` | 1 |
| `surface_memorizer` | 9.7% | `False` | 3 |
| `shallow_copypaster` | 10.0% | `False` | 3 |

## Cloud Deployment (Split Vercel + Railway/Render)

1. **Database:** Provision free PostgreSQL with `pgvector` (e.g., Neon or Supabase) -> copy `DATABASE_URL` (`postgresql+asyncpg://...`).
2. **Backend (`backend/`):** Deploy to Railway (`backend/railway.toml`) or Render (`render.yaml`) and set `GEMINI_API_KEY`, `DEEPGRAM_API_KEY`, `DATABASE_URL`, and `ALLOWED_ORIGINS=https://your-app.vercel.app`.
3. **Frontend (`frontend/`):** Deploy to Vercel (`frontend/vercel.json`) and set `VITE_API_URL=https://your-backend-url`.

## Running Tests, Linting & Benchmark

```powershell
cd E:\Code\codeviva\backend
.venv\Scripts\ruff.exe check app tests evals
.venv\Scripts\pytest.exe -v
.venv\Scripts\python.exe -m evals.benchmark_viva
```
