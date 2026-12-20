import httpx
import pytest

from shared.files_http import files_request_headers
from shared.mcp_files_config import mcp_files_base_url, mcp_files_sse_url
from shared.mcp_http import mcp_request_headers
from shared.mcp_rag_config import mcp_rag_base_url, mcp_rag_sse_url
from shared.rag_http import rag_request_headers
from shared.sandbox_http import sandbox_request_headers
from shared.google_identity import (
    GoogleIdentityError,
    cloud_run_audience,
    cloud_run_auth_headers,
    google_id_token,
)


def test_http_url_is_not_cloud_run():
    assert cloud_run_audience("http://files:8004") is None
    assert cloud_run_auth_headers("http://127.0.0.1:8004") == {}


def test_https_url_is_the_cloud_run_audience():
    assert (
        cloud_run_audience("https://arts-files.example.run.app/")
        == "https://arts-files.example.run.app"
    )


def test_env_token_skips_metadata(monkeypatch):
    monkeypatch.setenv("GOOGLE_ID_TOKEN", "laptop-token")

    def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("metadata should not be called")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert google_id_token("https://arts-files.example.run.app", client=client) == (
            "laptop-token"
        )


def test_metadata_id_token_uses_the_files_audience(monkeypatch):
    monkeypatch.delenv("GOOGLE_ID_TOKEN", raising=False)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text="cloud-run-token")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        token = google_id_token("https://arts-files.example.run.app", client=client)

    assert token == "cloud-run-token"
    request = seen[0]
    assert request.headers["Metadata-Flavor"] == "Google"
    assert "audience=https%3A%2F%2Farts-files.example.run.app" in str(request.url)


def test_metadata_failure_raises(monkeypatch):
    monkeypatch.delenv("GOOGLE_ID_TOKEN", raising=False)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="denied")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(GoogleIdentityError, match="HTTP 403"):
            google_id_token("https://arts-files.example.run.app", client=client)


def test_local_files_headers_keep_the_service_token(monkeypatch):
    monkeypatch.setenv("FILES_BASE_URL", "http://files:8004")
    monkeypatch.setenv("ARTS_SERVICE_TOKEN", "local-secret")
    monkeypatch.delenv("GOOGLE_ID_TOKEN", raising=False)
    assert files_request_headers() == {"Authorization": "Bearer local-secret"}


def test_cloud_files_headers_use_the_google_token(monkeypatch):
    monkeypatch.setenv("FILES_BASE_URL", "https://arts-files.example.run.app")
    monkeypatch.setenv("ARTS_SERVICE_TOKEN", "local-secret")
    monkeypatch.setenv("GOOGLE_ID_TOKEN", "cloud-token")
    assert files_request_headers() == {"Authorization": "Bearer cloud-token"}


def test_local_rag_headers_keep_the_service_token(monkeypatch):
    monkeypatch.setenv("RAG_BASE_URL", "http://rag:8002")
    monkeypatch.setenv("ARTS_SERVICE_TOKEN", "local-secret")
    monkeypatch.delenv("GOOGLE_ID_TOKEN", raising=False)
    assert rag_request_headers() == {"Authorization": "Bearer local-secret"}


def test_cloud_rag_headers_use_the_google_token(monkeypatch):
    monkeypatch.setenv("RAG_BASE_URL", "https://arts-rag.example.run.app")
    monkeypatch.setenv("ARTS_SERVICE_TOKEN", "local-secret")
    monkeypatch.setenv("GOOGLE_ID_TOKEN", "cloud-token")
    assert rag_request_headers() == {"Authorization": "Bearer cloud-token"}


def test_local_sandbox_headers_keep_the_service_token(monkeypatch):
    monkeypatch.setenv("SANDBOX_BASE_URL", "http://sandbox:8006")
    monkeypatch.setenv("ARTS_SERVICE_TOKEN", "local-secret")
    monkeypatch.delenv("GOOGLE_ID_TOKEN", raising=False)
    assert sandbox_request_headers() == {"Authorization": "Bearer local-secret"}


def test_cloud_sandbox_headers_use_the_google_token(monkeypatch):
    monkeypatch.setenv("SANDBOX_BASE_URL", "https://arts-sandbox.example.run.app")
    monkeypatch.setenv("ARTS_SERVICE_TOKEN", "local-secret")
    monkeypatch.setenv("GOOGLE_ID_TOKEN", "cloud-token")
    assert sandbox_request_headers() == {"Authorization": "Bearer cloud-token"}


def test_mcp_base_url_strips_sse_for_the_cloud_run_audience(monkeypatch):
    monkeypatch.setenv("MCP_RAG_BASE_URL", "https://arts-mcp-rag.example.run.app/sse")
    monkeypatch.setenv("MCP_FILES_BASE_URL", "https://arts-mcp-files.example.run.app/")
    assert mcp_rag_base_url() == "https://arts-mcp-rag.example.run.app"
    assert mcp_rag_sse_url() == "https://arts-mcp-rag.example.run.app/sse"
    assert mcp_files_base_url() == "https://arts-mcp-files.example.run.app"
    assert mcp_files_sse_url() == "https://arts-mcp-files.example.run.app/sse"


def test_local_mcp_headers_keep_the_service_token(monkeypatch):
    monkeypatch.setenv("ARTS_SERVICE_TOKEN", "local-secret")
    monkeypatch.delenv("GOOGLE_ID_TOKEN", raising=False)
    assert mcp_request_headers("http://mcp-rag:8003") == {
        "Authorization": "Bearer local-secret"
    }


def test_cloud_mcp_headers_use_the_google_token(monkeypatch):
    monkeypatch.setenv("ARTS_SERVICE_TOKEN", "local-secret")
    monkeypatch.setenv("GOOGLE_ID_TOKEN", "cloud-token")
    assert mcp_request_headers("https://arts-mcp-rag.example.run.app") == {
        "Authorization": "Bearer cloud-token"
    }
    assert mcp_request_headers("https://arts-mcp-files.example.run.app/sse") == {
        "Authorization": "Bearer cloud-token"
    }

