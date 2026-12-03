import os
from pathlib import Path

import pytest

from daily_dev_tools.config import Settings, load_settings, resolve_path, to_native_path
from daily_dev_tools.core.maven import build_env, find_mvn, order_repos
from daily_dev_tools.core.repos import Repo


def _repo(name: str) -> Repo:
    return Repo(path=Path(name), name=name)


def test_order_repos_pone_core_primero():
    repos = [
        _repo("service-a"),
        _repo("parent"),
        _repo("library"),
        _repo("dependencies"),
        _repo("model-domain"),
        _repo("cross-model-json"),
        _repo("otro"),
    ]

    ordered = [r.name for r in order_repos(repos)]

    assert ordered == [
        "dependencies",
        "library",
        "parent",
        "cross-model-json",
        "model-domain",
        "service-a",
        "otro",
    ]


def test_build_env_usa_java_y_aws(tmp_path):
    settings = Settings(
        java_home=tmp_path / "jdk",
        java_version="25",
        workspace_path=tmp_path,
        worktree_path=tmp_path / "wt",
        aws_profile="PERFIL",
        aws_region="region-1",
        spring_profile="dev",
        run_apps_log_dir=None,
        pom_version_properties=("backend-parent.version",),
    )

    env = build_env(settings)

    assert env["JAVA_HOME"] == to_native_path(tmp_path / "jdk")
    assert env["AWS_PROFILE"] == "PERFIL"
    assert env["AWS_REGION"] == "region-1"
    assert env["SPRING_PROFILES_ACTIVE"] == "dev"
    assert env["PATH"].startswith(f"{to_native_path(tmp_path / 'jdk')}/bin")


def test_to_native_path():
    if os.name == "nt":
        assert to_native_path("/c/Development/worktrees") == "C:/Development/worktrees"
        assert to_native_path("/d") == "D:/"
    else:
        assert to_native_path("/c/Development/worktrees") == "/c/Development/worktrees"


def test_resolve_path_relativa(tmp_path):
    assert resolve_path("logs", base=tmp_path) == (tmp_path / "logs").resolve()
    assert resolve_path(None) is None


def test_find_mvn_respeta_ddt_mvn(monkeypatch, tmp_path):
    fake = tmp_path / "mvn.cmd"
    fake.write_text("@echo off\n", encoding="utf-8")
    monkeypatch.setenv("DDT_MVN", str(fake))

    assert find_mvn() == str(fake)


def test_find_mvn_falla_si_ddt_mvn_no_existe(monkeypatch, tmp_path):
    monkeypatch.setenv("DDT_MVN", str(tmp_path / "no-existe"))

    with pytest.raises(RuntimeError):
        find_mvn()


def test_load_settings_lee_env(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "daily_dev_tools.config._env_file_values",
        lambda: {
            "WORKSPACE_PATH": "/c/workspace",
            "WORKTREE_PATH": "/c/worktrees",
            "JAVA_HOME": "/c/jdk25",
            "JAVA_VERSION": "25",
            "AWS_PROFILE": "P",
            "AWS_REGION": "r",
            "SPRING_PROFILES_ACTIVE": "test",
        },
    )
    for name in ("WORKSPACE_PATH", "WORKTREE_PATH", "JAVA_HOME", "JAVA_VERSION",
                 "AWS_PROFILE", "AWS_REGION", "SPRING_PROFILES_ACTIVE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("DDT_JAVA_HOME", raising=False)

    settings = load_settings()

    assert settings.java_version == "25"
    assert settings.aws_profile == "P"
    assert settings.spring_profile == "test"
    assert settings.workspace_path is not None
    assert settings.worktree_path is not None
