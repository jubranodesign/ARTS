# Sandbox HTTP (pytest for the target repository)

`services/sandbox_api.py` runs tests for the repository under test (`REPO_PATH`) through `utils.testing.run_tests`: a BYOR runner (`ARTS_TEST_RUNNER` or `REPO_PATH/.arts/runner.py`) when set, otherwise pytest for Python. It does **not** install ARTS. Optional `install: true` runs `pip install -r requirements.txt`, or `pip install .` when the target repo has only `pyproject.toml`.

```
Target (future): LangGraph executor → SANDBOX_BASE_URL
Today:           executor → utils.testing.run_tests on the host; this service is for Docker / Cloud Run
```

Same env names locally and in the cloud. No cloud SDKs.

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
| `SANDBOX_BASE_URL` | Future executor client. Host `http://127.0.0.1:8006` |

Image: `docker/sandbox/Dockerfile` + `requirements-sandbox.txt`.
