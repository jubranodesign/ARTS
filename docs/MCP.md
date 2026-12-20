# MCP RAG search server (researcher → RAG)

Async MCP server (`mcp_servers/rag_server.py`) proxies researcher search tools to **RAG HTTP** (`RAG_BASE_URL`). Transport: **SSE** on `MCP_RAG_HOST`/`MCP_RAG_PORT` (default `8003`).

```
LangGraph → MCP RAG (SSE) → RAG HTTP → Postgres
```

`graph/builder.py` loads these tools at startup. MCP RAG and RAG must already be running. When `ARTS_SERVICE_TOKEN` is set, the graph sends it on the SSE connection and RAG requires the same bearer (except `GET /health`). Local Compose keeps `MCP_RAG_BASE_URL=http://mcp-rag:8003` and `RAG_BASE_URL=http://rag:8002`. When `MCP_RAG_BASE_URL` is an `https://` Cloud Run URL, the graph sends a Google ID token for that MCP service. When `RAG_BASE_URL` is an `https://` Cloud Run URL, MCP RAG sends a Google ID token instead. Cloud Run issues that token from the metadata server. A laptop sets `GOOGLE_ID_TOKEN`. Leave `ARTS_SERVICE_TOKEN` empty on the private Cloud Run RAG and MCP RAG services, because Cloud Run already uses `Authorization`.

## Run MCP RAG + RAG (verify without the graph)

```bash
docker compose up -d postgres rag mcp-rag
# Or on the host:
python -m services.rag_api
python -m mcp_servers.rag_server
```

Use an MCP client (Inspector, or your IDE) against `http://127.0.0.1:8003/sse`.

## Docker

```bash
docker compose up -d --build
```

- MCP RAG SSE: `http://127.0.0.1:8003/sse`
- RAG: `http://127.0.0.1:8002`

## Env

| Variable | Who | Notes |
|----------|-----|--------|
| `MCP_RAG_HOST` / `MCP_RAG_PORT` | MCP RAG server | Default `8003`; compose `0.0.0.0` |
| `MCP_RAG_BASE_URL` | graph client | Base URL; client adds `/sse`. Cloud Run MCP RAG uses the `https://` service URL |
| `RAG_BASE_URL` | MCP RAG server | Host `http://127.0.0.1:8002`; compose `http://rag:8002`. Cloud Run RAG uses the `https://` service URL |
| `GOOGLE_ID_TOKEN` | graph client and MCP RAG server | Optional. Used when an `https://` Cloud Run URL is set and the metadata server is absent |
| `ARTS_SERVICE_TOKEN` | MCP RAG and RAG | Same secret. Empty skips checks. Leave empty on private Cloud Run RAG and MCP RAG |

Template: `docker/mcp-rag.env.example` (optional `.env.mcp-rag` for compose)

## Image

`docker/mcp-rag/Dockerfile` + `requirements-mcp-rag.txt` (no agents/graph).

## File tools (separate MCP)

Read/write/patch use **another** MCP process (`mcp_servers/files_server.py`, port **8005**) → Files HTTP (`FILES.md`). Search tools stay on this server (`8003`).