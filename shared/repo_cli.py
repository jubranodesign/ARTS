import argparse
import os

_CLIENT_REPO_PATH_HELP = (
    "Do not send repo_path in HTTP requests; configure REPO_PATH for this service "
    "(e.g. /workspace/repo in Docker)."
)


def add_repo_path_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--repo-path",
        metavar="PATH",
        help="Path to the target repository (sets/overrides REPO_PATH for this run).",
    )


def resolve_repo_path(cli_value: str | None) -> str:
    """Set REPO_PATH from cli_value when given, then return the resolved path.

    For one-shot CLI only (ingest.py, main --repo-path). Do not use from long-lived
    HTTP workers — use service_repo_root() instead.

    Raises RuntimeError when no repository path is available.
    CLI entry points catch that and exit; HTTP callers map it to a response.
    """
    from shared.paths import get_repo_path

    if cli_value and cli_value.strip():
        os.environ["REPO_PATH"] = os.path.abspath(os.path.expanduser(cli_value.strip()))
    return get_repo_path()


def service_repo_root(request_repo_path: str | None = None) -> str:
    """Return REPO_PATH for HTTP services without mutating os.environ."""
    from shared.paths import get_repo_path

    if request_repo_path and str(request_repo_path).strip():
        raise RuntimeError(_CLIENT_REPO_PATH_HELP)
    return get_repo_path()