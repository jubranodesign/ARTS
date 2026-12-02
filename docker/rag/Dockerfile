# RAG HTTP service (search + POST /ingest). Same image usable on Cloud Run.
FROM python:3.12-slim-bookworm

WORKDIR /app

COPY requirements-rag.txt .
RUN pip install --no-cache-dir -r requirements-rag.txt

COPY ingest.py .
COPY services/__init__.py services/__init__.py
COPY services/rag_api.py services/rag_api.py
COPY services/vector_db_service.py services/vector_db_service.py
COPY services/code_processor.py services/code_processor.py
COPY services/document_factory.py services/document_factory.py
COPY services/scanner.py services/scanner.py
COPY shared/ shared/
COPY utils/ utils/

ENV PYTHONUNBUFFERED=1 \
    RAG_HOST=0.0.0.0 \
    RAG_PORT=8002 \
    REPO_PATH=/workspace/repo

EXPOSE 8002

CMD ["python", "-m", "services.rag_api"]