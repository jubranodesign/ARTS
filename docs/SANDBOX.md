# Sandbox HTTP (pytest for the target repository)

`services/sandbox_api.py` runs tests for the repository under test (`REPO_PATH`) through `utils.testing.run_tests`: a BYOR runner (`ARTS_TEST_RUNNER` or `REPO_PATH/.arts/runner.py`) when set, otherwise pytest for Python. It does **not** install ARTS. The graph executor sends `install: true`, which runs `pip install -r requirements.txt`, or `pip install .` when the target repo has only `pyproject.toml`, before pytest.

```
LangGraph executor → POST /run on SANDBOX_BASE_URL
```

The graph executor already uses this service. Do not send `repo_path`; the sandbox reads its own `REPO_PATH`. When `ARTS_SERVICE_TOKEN` is set, `/run` requires the bearer. `GET /health` stays open. Local Compose keeps `SANDBOX_BASE_URL=http://sandbox:8006` and leaves GitHub coordinates unset so Sandbox uses the shared mount. When `SANDBOX_BASE_URL` is an `https://` Cloud Run URL, the graph sends a Google ID token. Cloud Run issues that token from the metadata server. A laptop sets `GOOGLE_ID_TOKEN`. Leave `ARTS_SERVICE_TOKEN` empty on the private Cloud Run Sandbox, because Cloud Run already uses `Authorization`. When `GITHUB_OWNER`, `GITHUB_REPO`, and `GITHUB_SHA` are set, Sandbox extracts that snapshot into `REPO_PATH`, then copies `test_path` from Files before pytest.

## Run

```bash
# REPO_PATH in .env
python -m services.sandbox_api
```

Docker:

```bash
cp docker/sandbox.env.example .env.sandbox
docker compose up -d --build sandbox
```

- API: `http://127.0.0.1:8006/docs`
- `GET /health`
- `POST /run` body: `test_path` (relative), optional `target_file`, `timeout`, `install`

Response: `status` is `passed` or `failed`, plus `logs`.

## Env

| Variable | Notes |
|----------|--------|
| `REPO_PATH` | Target repository. Compose mounts it at `/workspace/repo`. Cloud Run extracts the GitHub snapshot here |
| `GITHUB_OWNER` / `GITHUB_REPO` / `GITHUB_SHA` | Unset: use the mount. Set: load that snapshot into `REPO_PATH` |
| `GCS_BUCKET` or `SNAPSHOT_STORE_DIR` | Where the snapshot tarball is read. Bucket wins when set |
| `GITHUB_TOKEN` | Needed only when the snapshot archive is not already stored |
| `FILES_BASE_URL` | Used in snapshot mode to pull the test file. Compose `http://files:8004`. Cloud Run Files uses the `https://` service URL |
| `GOOGLE_ID_TOKEN` | Optional. Used when `FILES_BASE_URL` or the graph `SANDBOX_BASE_URL` is `https://` and the metadata server is absent |
| `SANDBOX_HOST` / `SANDBOX_PORT` | Bind. Default `8006`. Cloud Run sets `PORT` |
| `SANDBOX_BASE_URL` | Graph executor. Host `http://127.0.0.1:8006`. Cloud Run Sandbox uses the `https://` service URL |
| `ARTS_SERVICE_TOKEN` | Optional bearer. Empty skips checks. Leave empty on private Cloud Run Sandbox |

Image: `docker/sandbox/Dockerfile` + `requirements-sandbox.txt`.
