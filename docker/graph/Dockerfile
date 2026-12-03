# LangGraph agent HTTP service (POST /runs).
FROM python:3.12-slim-bookworm

WORKDIR /app

COPY requirements-graph.txt .
RUN pip install --no-cache-dir -r requirements-graph.txt

COPY agents/ agents/
COPY graph/ graph/
COPY ml_predictor/ ml_predictor/
COPY shared/ shared/
COPY utils/ utils/
COPY services/__init__.py services/__init__.py
COPY services/graph_api.py services/graph_api.py

ENV PYTHONUNBUFFERED=1 \
    GRAPH_HOST=0.0.0.0 \
    GRAPH_PORT=8007 \
    REPO_PATH=/workspace/repo

EXPOSE 8007

CMD ["python", "-m", "services.graph_api"]