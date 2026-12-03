# MCP RAG search server (researcher → RAG)

Async MCP server (`mcp_servers/rag_server.py`) proxies researcher search tools to **RAG HTTP** (`RAG_BASE_URL`). Transport: **SSE** on `MCP_RAG_HOST`/`MCP_RAG_PORT` (default `8003`).

```
LangGraph → MCP RAG (SSE) → RAG HTTP → Postgres
```

`graph/builder.py` loads these tools at startup. MCP RAG and RAG must already be running. When `ARTS_SERVICE_TOKEN` is set, the graph sends it on the SSE connection and RAG requires the same bearer (except `GET /health`).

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
| `MCP_RAG_BASE_URL` | graph client | Base URL; client adds `/sse` |
| `RAG_BASE_URL` | MCP RAG server | Host `http://127.0.0.1:8002`; compose `http://rag:8002` |
| `ARTS_SERVICE_TOKEN` | MCP RAG and RAG | Same secret. Empty skips checks |

Template: `docker/mcp-rag.env.example` (optional `.env.mcp-rag` for compose)

## Image

`docker/mcp-rag/Dockerfile` + `requirements-mcp-rag.txt` (no agents/graph).

## File tools (separate MCP)

Read/write/patch use **another** MCP process (`mcp_servers/files_server.py`, port **8005**) → Files HTTP (`FILES.md`). Search tools stay on this server (`8003`).