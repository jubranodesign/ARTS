# MCP search server (async tools → RAG HTTP). SSE on MCP_PORT.
FROM python:3.12-slim-bookworm

WORKDIR /app

COPY requirements-mcp.txt .
RUN pip install --no-cache-dir -r requirements-mcp.txt

COPY mcp_servers/ mcp_servers/
COPY shared/__init__.py shared/__init__.py
COPY shared/mcp_config.py shared/mcp_config.py

ENV PYTHONUNBUFFERED=1 \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8003 \
    RAG_BASE_URL=http://rag:8002

EXPOSE 8003

CMD ["python", "-m", "mcp_servers.rag_server"]