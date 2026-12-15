import io
import tarfile

import httpx
import pytest

from shared.github_tarball import GitHubTarballError, download_github_tarball


def _tar_gz(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        for name, data in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _client(status: int, body: bytes, *, seen: list[httpx.Request] | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_download_extracts_single_top_level_directory(tmp_path):
    payload = _tar_gz({"acme-demo-abc123/pkg/mod.py": b"print(1)\n"})
    seen: list[httpx.Request] = []
    with _client(200, payload, seen=seen) as client:
        root = download_github_tarball(
            "acme",
            "demo",
            "abc123",
            "secret-token",
            dest_dir=tmp_path / "out",
            client=client,
        )

    assert root == tmp_path / "out" / "acme-demo-abc123"
    assert (root / "pkg" / "mod.py").read_text(encoding="utf-8") == "print(1)\n"
    request = seen[0]
    assert request.url.path == "/repos/acme/demo/tarball/abc123"
    assert request.headers["Authorization"] == "Bearer secret-token"


def test_missing_token_does_not_call_github():
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, content=b"")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(GitHubTarballError, match="token is required"):
            download_github_tarball("acme", "demo", "abc123", "  ", client=client)

    assert called is False


def test_github_error_status_raises(tmp_path):
    with _client(404, b"not found") as client:
        with pytest.raises(GitHubTarballError, match="HTTP 404"):
            download_github_tarball(
                "acme",
                "demo",
                "missing",
                "secret-token",
                dest_dir=tmp_path,
                client=client,
            )


def test_path_traversal_is_refused(tmp_path):
    payload = _tar_gz({"../outside.txt": b"nope"})
    outside = tmp_path.parent / "outside.txt"
    with _client(200, payload) as client:
        with pytest.raises(GitHubTarballError, match="unsafe path"):
            download_github_tarball(
                "acme",
                "demo",
                "abc123",
                "secret-token",
                dest_dir=tmp_path / "out",
                client=client,
            )
    assert not outside.exists()
