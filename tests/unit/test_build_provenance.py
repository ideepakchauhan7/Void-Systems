from __future__ import annotations

import subprocess
from pathlib import Path

from agents.shared.build_provenance import _cmake_project_version, get_build_provenance


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "CMakeLists.txt").write_text(
        "project(VoidSystemsInstitutional VERSION 3.0.0 LANGUAGES CXX C)\n",
        encoding="utf-8",
    )
    _git(repo, "add", "CMakeLists.txt")
    _git(repo, "commit", "-q", "-m", "initial")


def test_a_clean_repo_reports_a_full_sha_and_not_dirty(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)

    prov = get_build_provenance(repo)

    assert prov["git_sha"] is not None
    assert len(prov["git_sha"]) == 40
    assert prov["git_sha_short"] == prov["git_sha"][:12]
    assert prov["dirty"] is False
    assert prov["cmake_project_version"] == "3.0.0"


def test_an_untracked_file_makes_the_tree_dirty(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "scratch.txt").write_text("uncommitted\n", encoding="utf-8")

    prov = get_build_provenance(repo)

    assert prov["dirty"] is True
    # The SHA itself does not change just because the tree is dirty --
    # provenance still points at the last real commit.
    assert prov["git_sha"] is not None


def test_a_modified_tracked_file_makes_the_tree_dirty(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "CMakeLists.txt").write_text(
        "project(VoidSystemsInstitutional VERSION 3.0.1 LANGUAGES CXX C)\n",
        encoding="utf-8",
    )

    prov = get_build_provenance(repo)

    assert prov["dirty"] is True
    # cmake_project_version reads the working tree, not HEAD, so it
    # reflects the uncommitted edit -- this is intentional: a build run
    # against a dirty tree is described by what is actually on disk.
    assert prov["cmake_project_version"] == "3.0.1"


def test_an_annotated_tag_is_reflected_in_git_describe(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    _git(repo, "tag", "-a", "release-test-0001", "-m", "test tag")

    prov = get_build_provenance(repo)

    assert prov["git_describe"] == "release-test-0001"


def test_a_non_git_directory_returns_none_fields_rather_than_raising(tmp_path: Path) -> None:
    not_a_repo = tmp_path / "not_a_repo"
    not_a_repo.mkdir()

    prov = get_build_provenance(not_a_repo)

    assert prov["git_sha"] is None
    assert prov["git_sha_short"] is None
    assert prov["git_describe"] is None
    assert prov["git_branch"] is None
    assert prov["dirty"] is None
    assert prov["cmake_project_version"] is None


def test_cmake_project_version_parses_the_version_out_of_a_project_call(tmp_path: Path) -> None:
    cmake_file = tmp_path / "CMakeLists.txt"
    cmake_file.write_text(
        "cmake_minimum_required(VERSION 3.20)\n"
        "project(VoidSystemsInstitutional VERSION 3.0.0 LANGUAGES CXX C)\n",
        encoding="utf-8",
    )

    # cmake_minimum_required's own "VERSION 3.20" must not be mistaken for
    # the project version -- only project()'s VERSION clause counts.
    assert _cmake_project_version(cmake_file) == "3.0.0"


def test_cmake_project_version_is_none_when_the_file_is_missing(tmp_path: Path) -> None:
    assert _cmake_project_version(tmp_path / "does_not_exist.txt") is None


def test_default_repo_root_is_this_repository() -> None:
    # Every other test passes a repo explicitly, which is how a default one level
    # above the repo (all fields null, evidence reading "unknown build") went unseen.
    from agents.shared.build_provenance import _REPO_ROOT

    assert (_REPO_ROOT / "CMakeLists.txt").is_file()
    assert _cmake_project_version(_REPO_ROOT / "CMakeLists.txt") is not None
