# Files HTTP service (read / write / patch). Same pattern as RAG for Cloud Run.
FROM python:3.12-slim-bookworm

WORKDIR /app

COPY requirements-files.txt .
RUN pip install --no-cache-dir -r requirements-files.txt

COPY services/__init__.py services/__init__.py
COPY services/files_api.py services/files_api.py
COPY shared/ shared/
COPY utils/ utils/

ENV PYTHONUNBUFFERED=1 \
    FILES_HOST=0.0.0.0 \
    FILES_PORT=8004 \
    REPO_PATH=/workspace/repo

EXPOSE 8004

CMD ["python", "-m", "services.files_api"]