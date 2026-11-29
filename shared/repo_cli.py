import argparse
import os


def add_repo_path_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--repo-path",
        metavar="PATH",
        help="Path to the target repository (sets/overrides REPO_PATH for this run).",
    )


def resolve_repo_path(cli_value: str | None) -> str:
    """Set REPO_PATH from cli_value when given, then return the resolved path.

    Raises RuntimeError when no repository path is available.
    CLI entry points catch that and exit; HTTP callers map it to a response.
    """
    from shared.paths import get_repo_path

    if cli_value and cli_value.strip():
        os.environ["REPO_PATH"] = os.path.abspath(os.path.expanduser(cli_value.strip()))
    return get_repo_path()
