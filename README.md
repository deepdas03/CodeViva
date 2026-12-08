# CodeViva

An oral code-defense tool that reads a GitHub repository, picks the most complex and connected functions, and quizzes you over voice or text on how your own code actually works.

Built for students and developers prepping for project vivas and technical interviews—you get a pass/fail percentage breakdown at the end along with what you missed and how to explain it properly.

**Live app:** https://code-viva-three.vercel.app *(first load may take ~30s if the free backend instance is waking up)*

---

## How it works

1. **Pick a repo** — Paste a public GitHub URL, or pull up your GitHub profile in the repo picker modal and select one.
2. **Static & Git analysis** — Instead of stuffing raw files into a prompt, the backend clones the repo in a temp workspace, extracts functions/classes with `tree-sitter`, flags large single-commit drops via `GitPython`, and builds a `NetworkX` call graph to rank hotspot functions.
3. **Voice or text defense** — A FastAPI state machine asks questions tied to specific files and line ranges. In voice mode, extracted symbol names (`refresh_token`, `pgvector`, etc.) are injected into Deepgram/Whisper as vocabulary hints so technical terms don't get mangled, and questions are spoken with `edge-tts`.
4. **Follow-up probing & solutions** — Vague or shallow answers trigger a targeted follow-up question. Once finished, you get a scorecard with a pass threshold, category breakdown, and side-by-side solutions for anything you got wrong—plus a retry option per question.

---

## Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy (async), PostgreSQL (`pgvector`) or SQLite locally, Redis + ARQ (falls back to in-process async tasks locally)
- **Code Analysis & AI:** `tree-sitter` (Python, JS/TS, Java, Go, C/C++, plus `.ipynb`, HTML/CSS/Vue/Svelte), `radon`, `NetworkX`, `GitPython`, Gemini (`gemini-3.5-flash` + `gemini-embedding-001`) or OpenAI, Deepgram Nova-2, `edge-tts`
- **Frontend:** React 19, Vite, TypeScript, Tailwind CSS, Framer Motion, `prism-react-renderer`

---

## Running locally

### Prerequisites
- Python 3.12+
- Node.js 20+
- Git

### 1. Environment setup

```bash
cp .env.example .env
```

The app runs locally with SQLite and no Redis required. Add keys to `.env` when you want live LLM grading and voice transcription (without keys, the backend falls back to deterministic AST-based questioning/scoring in text mode):

- `GEMINI_API_KEY` (or `OPENAI_API_KEY`) — question generation, grading, and symbol embeddings
- `DEEPGRAM_API_KEY` — speech-to-text for voice answers
- `GITHUB_TOKEN` *(optional)* — raises GitHub API rate limits when browsing profiles

### 2. Backend

```bash
cd backend
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload
```

API docs will be at `http://127.0.0.1:8000/docs`.

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### Docker (optional: Postgres + pgvector + Redis)

```bash
cp .env.example .env
docker compose up --build
```

---

## Project layout

```text
├── backend/
│   ├── app/
│   │   ├── api/          # REST endpoints (projects, sessions, github picker) & WebSocket
│   │   ├── db/           # SQLAlchemy models (Project, CodeSymbol, VivaSession, VivaTurn)
│   │   ├── ingestion/    # Cloner, git history analyzer, tree-sitter parser, call graph, worker
│   │   ├── middleware/   # Per-IP sliding-window rate limiter
│   │   ├── viva/         # Hybrid retriever, question generator, evaluator, FSM
│   │   └── voice/        # AST-primed STT (Deepgram/Whisper) and edge-tts
│   ├── evals/            # Offline persona benchmark (true author vs memorizer vs copy-paster)
│   └── tests/            # Pytest suite (20 tests)
└── frontend/
    └── src/
        ├── components/   # GitHub picker modal, code viewer, mic recorder, motion gauge, review cards
        └── pages/        # Home, VivaRoom, Report
```

---

## Tests & lint

```bash
cd backend
ruff check app tests evals
pytest -v
python -m evals.benchmark_viva
```

```bash
cd frontend
npm run build
```

---

## Deployment

Includes configs for split hosting (`frontend/vercel.json`, `backend/railway.toml`, `render.yaml`):

1. **Database:** Create a PostgreSQL instance with `pgvector` (e.g., Neon or Supabase) and grab the `postgresql+asyncpg://` connection string.
2. **Backend:** Deploy `backend/` on Railway or Render with `DATABASE_URL`, `GEMINI_API_KEY`, `DEEPGRAM_API_KEY`, and `ALLOWED_ORIGINS=https://your-frontend.vercel.app`.
3. **Frontend:** Deploy `frontend/` on Vercel with `VITE_API_URL=https://your-backend-url`.
