# RAG HTTP service

Postgres + pgvector store exposed over FastAPI (`services/rag_api.py`). Same ingest logic as `ingest.py`.

## Postgres (like local compose)

```bash
docker compose up -d postgres
```

- Host URL: `postgresql://arts:arts@localhost:5433/arts` (`DATABASE_URL` in `.env`)
- Init on first start: `docker/postgres/init.sql` (pgvector extension)
- Data volume: `arts_pgdata`

## Run RAG only

### On the host

```bash
# Postgres already up; keys in .env or .env.rag
set DATABASE_URL=postgresql://arts:arts@localhost:5433/arts
python -m services.rag_api
curl http://127.0.0.1:8002/health
```

### Docker (postgres + RAG)

```bash
cp docker/rag.env.example .env.rag
# GOOGLE_API_KEY, GROQ_API_KEY (ingest), REPO_PATH = host path to target repo
docker compose up -d --build
```

- RAG on the host: **`RAG_BASE_URL`** default `http://127.0.0.1:8002`
- Inside compose network: `http://rag:8002`
- `DATABASE_URL` in the container is set to `@postgres:5432` (compose override)
- Ingest in Docker: repo mounted at `/workspace/repo` (`REPO_PATH` in container)

Cloud Run: set the same env names via **variables + Secret Manager** (no `.env.rag` file in the image).

## Researcher access

**Today:** the graph uses `VectorDBService` in-process for search (same Postgres as RAG).

**Planned:** researcher tools → [MCP](MCP.md) (SSE) → these HTTP routes:

- `POST /search/bm25`
- `POST /search/golden-tests`
- `POST /search/source`

File tools stay in the graph process.

## Env contract

| Variable | Required | Notes |
|----------|----------|--------|
| `DATABASE_URL` | yes | Host `localhost:5433`; container `postgres:5432` |
| `GOOGLE_API_KEY` | yes (search) | `EMBEDDINGS_PROVIDER=gemini` (default) |
| `RAG_BASE_URL` | no | Clients on the host; default `http://127.0.0.1:8002` |
| `RAG_HOST` / `RAG_PORT` | no | Server bind; Cloud Run may set `PORT` |
| `REPO_PATH` | ingest | Container path; compose uses `/workspace/repo` |
| `MODEL_PROVIDER` + API key | ingest | e.g. `groq` + `GROQ_API_KEY` |

Full RAG-only list: `docker/rag.env.example` → copy to `.env.rag` (gitignored).

## HTTP API

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/health` | Embedding count + BM25 present |
| `POST` | `/search/bm25` | BM25 search |
| `POST` | `/search/golden-tests` | Semantic (seed / tests) |
| `POST` | `/search/source` | Semantic (source) |
| `POST` | `/ingest` | Body: `mode` (`seed` \| `source` \| `both`). Do not send `repo_path`; use service `REPO_PATH` / compose mount |

**Ingest example (host):**

```bash
curl -X POST http://127.0.0.1:8002/ingest -H "Content-Type: application/json" -d "{\"mode\":\"both\"}"
```

## Docker image

Built from `docker/rag/Dockerfile` + `requirements-rag.txt` (no agents/graph). Clients should use `RAG_BASE_URL`, not hard-coded ports in code.