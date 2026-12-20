# MCP RAG search server (async tools → RAG HTTP). SSE on MCP_RAG_PORT.
FROM python:3.12-slim-bookworm

WORKDIR /app

COPY requirements-mcp-rag.txt .
RUN pip install --no-cache-dir -r requirements-mcp-rag.txt

COPY mcp_servers/rag_server.py mcp_servers/rag_server.py
COPY mcp_servers/__init__.py mcp_servers/__init__.py
COPY shared/__init__.py shared/__init__.py
COPY shared/google_identity.py shared/google_identity.py
COPY shared/http_json.py shared/http_json.py
COPY shared/mcp_rag_config.py shared/mcp_rag_config.py
COPY shared/rag_config.py shared/rag_config.py
COPY shared/rag_http.py shared/rag_http.py
COPY shared/service_token.py shared/service_token.py

ENV PYTHONUNBUFFERED=1 \
    MCP_RAG_HOST=0.0.0.0 \
    MCP_RAG_PORT=8003 \
    RAG_BASE_URL=http://rag:8002

EXPOSE 8003

CMD ["python", "-m", "mcp_servers.rag_server"]