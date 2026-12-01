# MCP search server (researcher → RAG)

Async MCP server (`mcp_servers/rag_server.py`) proxies researcher search tools to **RAG HTTP** (`RAG_BASE_URL`). Transport: **SSE** on `MCP_HOST`/`MCP_PORT` (default `8003`).

```
Target (future): LangGraph → MCP (SSE) → RAG → Postgres
Today:           LangGraph → VectorDBService in-process (sync); MCP+RAG for separate testing/deploy
```

The graph does **not** call MCP yet. A follow-up branch will use async graph tools + an MCP client. **Auth** is another later branch.

## Run MCP + RAG (verify without the graph)

```bash
docker compose up -d postgres rag mcp
# Or on the host:
python -m services.rag_api
python -m mcp_servers.rag_server
```

Use an MCP client (Inspector, or your IDE) against `http://127.0.0.1:8003/sse`.

## Docker

```bash
docker compose up -d --build
```

- MCP SSE: `http://127.0.0.1:8003/sse`
- RAG: `http://127.0.0.1:8002`

## Env

| Variable | Who | Notes |
|----------|-----|--------|
| `MCP_HOST` / `MCP_PORT` | MCP server | Default `8003`; compose `0.0.0.0` |
| `MCP_BASE_URL` | future graph client | Base URL; client adds `/sse` |
| `RAG_BASE_URL` | MCP server | Host `http://127.0.0.1:8002`; compose `http://rag:8002` |

Template: `docker/mcp.env.example`

## Image

`docker/mcp/Dockerfile` + `requirements-mcp.txt` (no agents/graph).