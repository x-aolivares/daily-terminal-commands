from pathlib import Path

import pytest

from daily_dev_tools.core.repos import (
    PatternError,
    compile_pattern,
    discover,
    has_main_class,
)


def _mkdir(path: Path) -> None:
    path.mkdir(parents=True)


def test_compile_pattern_valida(tmp_path):
    assert compile_pattern("transaction-").search("transaction-api")
    with pytest.raises(PatternError):
        compile_pattern("[")


def test_discover_filtra_y_ordena(tmp_path):
    _mkdir(tmp_path / "beta")
    (tmp_path / "beta" / "pom.xml").write_text("<project/>", encoding="utf-8")
    _mkdir(tmp_path / "alpha")
    (tmp_path / "alpha" / ".git").write_text("gitdir: x", encoding="utf-8")
    _mkdir(tmp_path / "gamma")
    _mkdir(tmp_path / "gamma" / "src" / "main" / "java")
    (tmp_path / "gamma" / "src" / "main" / "java" / "App.java").write_text(
        "public class App { public static void main(String[] a) {} }",
        encoding="utf-8",
    )
    _mkdir(tmp_path / "delta")
    (tmp_path / "delta" / ".git").mkdir()
    (tmp_path / "delta" / "pom.xml").write_text("<project/>", encoding="utf-8")
    _mkdir(tmp_path / ".oculto")
    (tmp_path / "archivo.txt").write_text("no soy carpeta", encoding="utf-8")

    pattern = compile_pattern(".*")
    assert [r.name for r in discover(tmp_path, pattern)] == [
        "alpha", "beta", "delta", "gamma",
    ]
    assert [r.name for r in discover(tmp_path, pattern, require_git=True)] == [
        "alpha", "delta",
    ]
    assert [r.name for r in discover(tmp_path, pattern, require_pom=True)] == [
        "beta", "delta",
    ]
    assert [r.name for r in discover(tmp_path, pattern, require_main=True)] == [
        "gamma",
    ]


def test_has_main_class_no_explota_sin_java(tmp_path):
    assert has_main_class(tmp_path) is False


def test_discover_root_inexistente(tmp_path):
    with pytest.raises(FileNotFoundError):
        discover(tmp_path / "no-existe", compile_pattern(".*"))
