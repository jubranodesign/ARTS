# Files HTTP + MCP (read / write / patch)

Async MCP server (`mcp_servers/files_server.py`) proxies the same file tools as the LangGraph agents to **Files HTTP** (`FILES_BASE_URL`). Transport: **SSE** on `MCP_FILES_HOST`/`MCP_FILES_PORT` (default `8005`).

```
LangGraph → MCP Files (SSE) → Files HTTP → REPO_PATH
```

`graph/builder.py` loads read/write/patch from this server. Do not send `repo_path` in HTTP bodies; Files uses its own `REPO_PATH`. When `ARTS_SERVICE_TOKEN` is set, MCP and Files require the same bearer (except `GET /health`). Local Compose keeps `MCP_FILES_BASE_URL=http://mcp-files:8005` and `FILES_BASE_URL=http://files:8004`. When `MCP_FILES_BASE_URL` is an `https://` Cloud Run URL, the graph sends a Google ID token for that MCP service. When `FILES_BASE_URL` is an `https://` Cloud Run URL, MCP Files and the graph Files client send a Google ID token instead. Cloud Run issues that token from the metadata server. A laptop sets `GOOGLE_ID_TOKEN`. Leave `ARTS_SERVICE_TOKEN` empty on the private Cloud Run Files and MCP Files services, because Cloud Run already uses `Authorization`.

## Tool ↔ route mapping

| Agent tool | Files HTTP | MCP tool |
|------------|------------|----------|
| `read_local_file` | `POST /read` | `read_local_file` |
| `write_local_file` | `POST /write` | `write_local_file` |
| `patch_test_code` | `POST /patch` | `patch_test_code` |

Response field for agents and Inspector: **`text`**.

## Run locally (without Docker)

```bash
# REPO_PATH in .env
python -m services.files_api
python -m mcp_servers.files_server
```

- Files API: `http://127.0.0.1:8004/docs`
- MCP SSE: `http://127.0.0.1:8005/sse`

## Docker Compose

```bash
docker compose up -d --build files mcp-files
```

| Service | Port | Notes |
|---------|------|--------|
| `files` | 8004 | Mounts `REPO_PATH` **read-write** at `/workspace/repo` |
| `mcp-files` | 8005 | `FILES_BASE_URL=http://files:8004` |

Env templates: `docker/files.env.example`, `docker/mcp-files.env.example`

## Env

| Variable | Who | Notes |
|----------|-----|--------|
| `REPO_PATH` | Files API | Required; default repo root for all routes. Cloud Run extracts the GitHub snapshot here |
| `GITHUB_OWNER` / `GITHUB_REPO` / `GITHUB_SHA` | Files API | Unset: use the mount. Set: load that snapshot into `REPO_PATH` |
| `GCS_BUCKET` or `SNAPSHOT_STORE_DIR` | Files API | Where the snapshot tarball is read. Bucket wins when set |
| `GITHUB_TOKEN` | Files API | Needed only when the snapshot archive is not already stored |
| `FILES_HOST` / `FILES_PORT` | Files API | Default `8004` |
| `FILES_BASE_URL` | MCP files server | Host `http://127.0.0.1:8004`; compose `http://files:8004`. Cloud Run Files uses the `https://` service URL |
| `GOOGLE_ID_TOKEN` | graph client and MCP files server | Optional. Used when an `https://` Cloud Run URL is set and the metadata server is absent |
| `MCP_FILES_HOST` / `MCP_FILES_PORT` | MCP files | Default `8005` |
| `MCP_FILES_BASE_URL` | graph client | Base URL; client adds `/sse`. Cloud Run MCP Files uses the `https://` service URL |
| `ARTS_SERVICE_TOKEN` | MCP Files and Files | Same secret. Empty skips checks. Leave empty on private Cloud Run Files and MCP Files |

## Images

- `docker/files/Dockerfile` + `requirements-files.txt`
- `docker/mcp-files/Dockerfile` + `requirements-mcp-files.txt`