# Isolated pytest runner. Installs the target repo on demand, not ARTS.
FROM python:3.12-slim-bookworm

WORKDIR /app

COPY requirements-sandbox.txt .
RUN pip install --no-cache-dir -r requirements-sandbox.txt

COPY services/__init__.py services/__init__.py
COPY services/sandbox_api.py services/sandbox_api.py
COPY shared/__init__.py shared/__init__.py
COPY shared/sandbox_config.py shared/sandbox_config.py
COPY shared/sandbox_repo.py shared/sandbox_repo.py
COPY shared/snapshot_repo.py shared/snapshot_repo.py
COPY shared/snapshot_store.py shared/snapshot_store.py
COPY shared/github_tarball.py shared/github_tarball.py
COPY shared/files_config.py shared/files_config.py
COPY shared/files_http.py shared/files_http.py
COPY shared/google_identity.py shared/google_identity.py
COPY shared/http_json.py shared/http_json.py
COPY shared/logging_config.py shared/logging_config.py
COPY shared/repo_cli.py shared/repo_cli.py
COPY shared/paths.py shared/paths.py
COPY shared/repo_language.py shared/repo_language.py
COPY shared/run_policy.py shared/run_policy.py
COPY shared/service_token.py shared/service_token.py
COPY utils/__init__.py utils/__init__.py
COPY utils/testing.py utils/testing.py
COPY utils/runner_loader.py utils/runner_loader.py
COPY utils/repo_files.py utils/repo_files.py

ENV PYTHONUNBUFFERED=1 \
    SANDBOX_HOST=0.0.0.0 \
    SANDBOX_PORT=8006 \
    REPO_PATH=/workspace/repo

EXPOSE 8006

CMD ["python", "-m", "services.sandbox_api"]
