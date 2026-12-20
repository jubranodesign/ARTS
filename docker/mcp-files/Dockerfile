# MCP file tools server (async tools → Files HTTP). SSE on MCP_FILES_PORT.
FROM python:3.12-slim-bookworm

WORKDIR /app

COPY requirements-mcp-files.txt .
RUN pip install --no-cache-dir -r requirements-mcp-files.txt

COPY mcp_servers/files_server.py mcp_servers/files_server.py
COPY mcp_servers/__init__.py mcp_servers/__init__.py
COPY shared/__init__.py shared/__init__.py
COPY shared/files_config.py shared/files_config.py
COPY shared/files_http.py shared/files_http.py
COPY shared/google_identity.py shared/google_identity.py
COPY shared/http_json.py shared/http_json.py
COPY shared/service_token.py shared/service_token.py
COPY shared/mcp_files_config.py shared/mcp_files_config.py

ENV PYTHONUNBUFFERED=1 \
    MCP_FILES_HOST=0.0.0.0 \
    MCP_FILES_PORT=8005 \
    FILES_BASE_URL=http://files:8004

EXPOSE 8005

CMD ["python", "-m", "mcp_servers.files_server"]