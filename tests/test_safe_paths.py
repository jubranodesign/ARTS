import os
import sys

import pytest

from shared.paths import get_safe_full_path, path_is_under_root


def test_get_safe_full_path_allows_file_under_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    target = repo / "pkg" / "mod.py"
    target.parent.mkdir()
    target.write_text("x", encoding="utf-8")

    resolved = get_safe_full_path(str(repo), "pkg/mod.py")

    assert resolved == str(target.resolve())


def test_get_safe_full_path_rejects_parent_traversal(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")

    assert get_safe_full_path(str(repo), "../secret.txt") == ""
    assert get_safe_full_path(str(repo), "pkg/../../secret.txt") == ""


def test_get_safe_full_path_rejects_absolute_path(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    assert get_safe_full_path(str(repo), str(repo / "foo.py")) == ""


@pytest.mark.skipif(sys.platform == "win32", reason="symlink privilege varies on Windows")
def test_get_safe_full_path_rejects_symlink_outside_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("x", encoding="utf-8")
    link = repo / "link.txt"
    link.symlink_to(outside)

    assert get_safe_full_path(str(repo), "link.txt") == ""


def test_path_is_under_root_matches_resolve(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    inner = repo / "a" / "b.py"
    inner.parent.mkdir()
    inner.write_text("x", encoding="utf-8")

    assert path_is_under_root(repo, inner)
    assert not path_is_under_root(repo, tmp_path / "other.txt")