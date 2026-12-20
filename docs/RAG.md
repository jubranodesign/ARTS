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

The graph loads MCP tools (`graph/mcp_tools.py`) and does not call `VectorDBService` itself.

```
LangGraph → MCP RAG (SSE) → RAG HTTP → Postgres
```

Routes:

- `POST /search/bm25`
- `POST /search/golden-tests`
- `POST /search/source`

`POST /search/bm25` wraps a bare symbol as `def <name>` (`def_name` / `class_name`) before BM25 ranking. File tools use the Files MCP server ([FILES.md](FILES.md)). The RAG worker caches the in-memory BM25 retriever; each search compares `COUNT` / `MAX(id)` on live `bm25_chunks` so host-side `ingest.py` updates are visible without restart.

When `ARTS_SERVICE_TOKEN` is set, send `Authorization: Bearer <token>`. `GET /health` stays open. Empty token skips the check (local Compose). MCP RAG sends a Google ID token when `RAG_BASE_URL` is the `https://` Cloud Run URL. Local Compose leaves GitHub coordinates unset so `POST /ingest/test-file` reads the shared mount. When `GITHUB_OWNER`, `GITHUB_REPO`, and `GITHUB_SHA` are set, RAG copies that test file from Files into `REPO_PATH` before indexing. When `FILES_BASE_URL` is an `https://` Cloud Run URL, RAG sends a Google ID token.

## Env contract

| Variable | Required | Notes |
|----------|----------|--------|
| `DATABASE_URL` | yes | Host `localhost:5433`; container `postgres:5432` |
| `GOOGLE_API_KEY` | yes (search) | `EMBEDDINGS_PROVIDER=gemini` (default) |
| `RAG_BASE_URL` | no | Clients on the host; default `http://127.0.0.1:8002` |
| `RAG_HOST` / `RAG_PORT` | no | Server bind; Cloud Run may set `PORT` |
| `REPO_PATH` | ingest | Container path; compose uses `/workspace/repo`. Clients must not send `repo_path`. Snapshot `POST /ingest/test-file` writes the Files copy here |
| `GITHUB_OWNER` / `GITHUB_REPO` / `GITHUB_SHA` | no | Unset: `POST /ingest/test-file` uses the mount. Set: pull that test file from Files |
| `FILES_BASE_URL` | snapshot test ingest | Compose `http://files:8004`. Cloud Run Files uses the `https://` service URL |
| `GOOGLE_ID_TOKEN` | no | Used when `FILES_BASE_URL` is `https://` and the metadata server is absent |
| `MODEL_PROVIDER` + API key | ingest | e.g. `groq` + `GROQ_API_KEY` |
| `ARTS_SERVICE_TOKEN` | no | Same value on every internal service. Empty skips auth |

Full RAG-only list: `docker/rag.env.example` → copy to `.env.rag` (gitignored).

## HTTP API

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/health` | Embedding count + BM25 present |
| `POST` | `/search/bm25` | BM25 search. Bare names are prefixed as `def` |
| `POST` | `/search/golden-tests` | Semantic (seed / tests) |
| `POST` | `/search/source` | Semantic (source) |
| `POST` | `/ingest` | Synchronous. Body: `mode` (`seed` \| `source` \| `both`). Do not send `repo_path`; use service `REPO_PATH` / compose mount. `200` only after the mode has been saved |
| `POST` | `/ingest/test-file` | Index one passing test file. Do not send `repo_path`. Snapshot mode copies the file from Files first |

**Ingest example (host):**

```bash
curl -X POST http://127.0.0.1:8002/ingest -H "Content-Type: application/json" -d "{\"mode\":\"both\"}"
```

## Docker image

Built from `docker/rag/Dockerfile` + `requirements-rag.txt` (no agents/graph). Clients should use `RAG_BASE_URL`, not hard-coded ports in code.