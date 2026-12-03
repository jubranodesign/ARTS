# Sandbox HTTP (pytest for the target repository)

`services/sandbox_api.py` runs tests for the repository under test (`REPO_PATH`) through `utils.testing.run_tests`: a BYOR runner (`ARTS_TEST_RUNNER` or `REPO_PATH/.arts/runner.py`) when set, otherwise pytest for Python. It does **not** install ARTS. The graph executor sends `install: true`, which runs `pip install -r requirements.txt`, or `pip install .` when the target repo has only `pyproject.toml`, before pytest.

```
LangGraph executor → POST /run on SANDBOX_BASE_URL
```

The graph executor already uses this service. Do not send `repo_path`; the sandbox reads its own `REPO_PATH`. When `ARTS_SERVICE_TOKEN` is set, `/run` requires the bearer. `GET /health` stays open.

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
| `REPO_PATH` | Target repository. Compose mounts it at `/workspace/repo` |
| `SANDBOX_HOST` / `SANDBOX_PORT` | Bind. Default `8006`. Cloud Run sets `PORT` |
| `SANDBOX_BASE_URL` | Graph executor. Host `http://127.0.0.1:8006` |
| `ARTS_SERVICE_TOKEN` | Optional bearer. Empty skips checks |

Image: `docker/sandbox/Dockerfile` + `requirements-sandbox.txt`.
