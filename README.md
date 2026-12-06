# JobRadar

AI-powered job aggregation, semantic search, personalized career matching, scheduled digest alerts, and admin scraper orchestration across company career sites.

## Architecture

- **`backend/`** — FastAPI + SQLAlchemy (Async) + PostgreSQL (`pgvector` 768-dim `BAAI/bge-base-en-v1.5` embeddings) + Alembic + JWT Auth.
- **`scraper/`** — Resumable, rate-limit-safe scrapers (`ibm`, `deloitte`, `tcs`) with local Ollama (`qwen2.5:3b`) structured extraction and a parallel background worker (`worker.py`).
- **`frontend/`** — Next.js 16 + TypeScript + Tailwind CSS workspace with Saved Views, Career Onboarding + AI Resume Auto-Fill, Scheduled Digest Alerts, and an Admin Control Center (`/admin`).

## Quick Start

### 1. Environment & PostgreSQL (`pgvector`)
```bash
cp .env.example .env
docker compose up -d
```

### 2. Local AI (Ollama)
```bash
ollama pull qwen2.5:3b
```

### 3. Backend Setup & Seed Locations
```bash
cd backend
uv sync
uv run alembic upgrade head
uv run python -m scripts.seed_locations
uv run uvicorn app.main:app --reload
```
Interactive API docs: `http://localhost:8000/docs`

### 4. Frontend Setup
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`.

### 5. Scrapers & Background Workers
```bash
# Run a single scraper (CLI)
cd scraper
uv sync
uv run playwright install chromium
uv run python run.py --site ibm --limit 10
uv run python run.py --site deloitte --limit 10
uv run python run.py --site tcs --limit 10

# Or run the parallel scraper worker (for Admin UI "Run Now" & schedules)
uv run python worker.py

# Run the scheduled digest email worker
cd ../backend
uv run python -m scripts.run_scheduler
```

### 6. Admin Access
Promote your user to Admin (`is_superuser=True`) and toggle **"Is admin mode on"** in the Profile menu:
```bash
cd backend
uv run python -m scripts.set_admin --user your-email-or-username
```

## Linting, Security & CI

- **Backend**: `cd backend && uv run ruff check app scripts tests && uv run pytest -v`
- **Scraper**: `cd scraper && uv run ruff check core sites tests run.py worker.py && uv run pytest -v`
- **Frontend**: `cd frontend && npm run lint && npm run build`
- **CI & SonarCloud**: Configured in [.github/workflows/ci.yml](.github/workflows/ci.yml) and [sonar-project.properties](sonar-project.properties).

## Deploying Frontend to Vercel

1. Import the repository on Vercel with **Root Directory** set to `frontend`.
2. Set `NEXT_PUBLIC_API_URL` in Vercel to `https://<your-backend-url>/api/v1`.
3. Update `CORS_ORIGINS` and `FRONTEND_URL` in your backend `.env` to include your Vercel domain.

## License

MIT — see [LICENSE](LICENSE).
