from __future__ import annotations

import os
from pathlib import Path

import pytest

from daily_dev_tools.core import hotreload


def pom(parent: tuple[str, str, str] | None) -> str:
    block = ""
    if parent:
        group, artifact, version = parent
        block = (f"<parent><groupId>{group}</groupId><artifactId>{artifact}</artifactId>"
                 f"<version>{version}</version></parent>")
    return f'<project xmlns="http://maven.apache.org/POM/4.0.0">{block}</project>'


@pytest.fixture
def m2(tmp_path, monkeypatch) -> Path:
    repo = tmp_path / "m2"
    monkeypatch.setenv("DDT_M2_REPO", str(repo))
    monkeypatch.delenv("DDT_DEVTOOLS_VERSION", raising=False)
    return repo


def write_parent(m2: Path, group: str, artifact: str, version: str, content: str) -> None:
    folder = m2.joinpath(*group.split("."), artifact, version)
    folder.mkdir(parents=True)
    (folder / f"{artifact}-{version}.pom").write_text(content, encoding="utf-8")


def make_project(tmp_path: Path, parent: tuple[str, str, str] | None) -> Path:
    project = tmp_path / "svc"
    project.mkdir()
    (project / "pom.xml").write_text(pom(parent), encoding="utf-8")
    return project


def test_boot_version_follows_parent_chain(tmp_path, m2):
    write_parent(m2, "com.yappy.service.backend", "backend-parent", "workspace",
                 pom(("org.springframework.boot", "spring-boot-starter-parent", "4.2.0")))
    project = make_project(tmp_path, ("com.yappy.service.backend", "backend-parent", "workspace"))
    assert hotreload.spring_boot_version(project) == "4.2.0"


def test_boot_version_direct_parent(tmp_path, m2):
    project = make_project(tmp_path, ("org.springframework.boot", "spring-boot-starter-parent", "3.5.1"))
    assert hotreload.spring_boot_version(project) == "3.5.1"


def test_boot_version_unknown_without_parent_pom(tmp_path, m2):
    project = make_project(tmp_path, ("com.yappy.service.backend", "backend-parent", "workspace"))
    assert hotreload.spring_boot_version(project) is None


def test_boot_version_override_from_env(tmp_path, m2, monkeypatch):
    monkeypatch.setenv("DDT_DEVTOOLS_VERSION", "9.9.9")
    assert hotreload.spring_boot_version(make_project(tmp_path, None)) == "9.9.9"


def test_ensure_jar_returns_existing_without_download(tmp_path, m2):
    project = make_project(tmp_path, ("org.springframework.boot", "spring-boot-starter-parent", "4.2.0"))
    jar = hotreload.devtools_jar("4.2.0")
    jar.parent.mkdir(parents=True)
    jar.write_bytes(b"jar")
    assert hotreload.ensure_devtools_jar(project, env={}) == jar


def test_ensure_jar_fails_clearly_without_version(tmp_path, m2):
    project = make_project(tmp_path, None)
    with pytest.raises(RuntimeError, match="DDT_DEVTOOLS_VERSION"):
        hotreload.ensure_devtools_jar(project, env={})


def test_devtools_args_and_env(tmp_path):
    jar = Path("/x/spring-boot-devtools-4.2.0.jar")
    assert hotreload.devtools_args(jar) == [
        f"-Dspring-boot.run.additional-classpath-elements={jar}"]
    assert hotreload.devtools_args(jar, tmp_path) == [
        f"-Dspring-boot.run.additional-classpath-elements={jar},{tmp_path}"]
    trigger = {"SPRING_DEVTOOLS_RESTART_TRIGGERFILE": ".reloadtrigger"}
    assert hotreload.devtools_env("3.5.1") == {**trigger, "SPRING_DEVTOOLS_LIVERELOAD_ENABLED": "false"}
    assert hotreload.devtools_env("4.2.0") == trigger
    assert hotreload.devtools_env(None) == trigger
    assert "-Dmaven.test.skip=true" in hotreload.FAST_FLAGS
    assert "-Djacoco.skip=true" in hotreload.FAST_FLAGS


def touch(path: Path, mtime: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    os.utime(path, (mtime, mtime))


def test_needs_compile_when_classes_missing(tmp_path):
    project = make_project(tmp_path, None)
    touch(project / "src/main/java/A.java", 1000)
    assert hotreload.needs_compile(project)


def test_needs_compile_false_when_up_to_date(tmp_path):
    project = make_project(tmp_path, None)
    os.utime(project / "pom.xml", (1000, 1000))
    touch(project / "src/main/java/A.java", 1000)
    touch(project / "target/classes/A.class", 2000)
    assert not hotreload.needs_compile(project)


def test_needs_compile_when_source_is_newer(tmp_path):
    project = make_project(tmp_path, None)
    os.utime(project / "pom.xml", (1000, 1000))
    touch(project / "target/classes/A.class", 2000)
    touch(project / "src/main/java/A.java", 3000)
    assert hotreload.needs_compile(project)


def test_needs_compile_when_resource_is_newer(tmp_path):
    project = make_project(tmp_path, None)
    os.utime(project / "pom.xml", (1000, 1000))
    touch(project / "target/classes/application.properties", 2000)
    touch(project / "src/main/resources/application.properties", 2500)
    assert hotreload.needs_compile(project)


def test_needs_compile_when_pom_is_newer(tmp_path):
    project = make_project(tmp_path, None)
    touch(project / "target/classes/A.class", 2000)
    os.utime(project / "pom.xml", (3000, 3000))
    assert hotreload.needs_compile(project)


def test_ds_store_is_ignored(tmp_path):
    project = make_project(tmp_path, None)
    os.utime(project / "pom.xml", (1000, 1000))
    touch(project / "target/classes/A.class", 2000)
    touch(project / "src/main/resources/.DS_Store", 9000)
    assert not hotreload.needs_compile(project)


def test_devtools_classpath_includes_yappy_jars(tmp_path, monkeypatch):
    monkeypatch.delenv("DDT_DEVTOOLS_RESTART_INCLUDE", raising=False)
    base = hotreload.ensure_devtools_classpath(tmp_path / "cp")
    props = (base / "META-INF/spring-devtools.properties").read_text(encoding="utf-8")
    assert props == "restart.include.ddt=/com/yappy/.+\\\\.jar\n"
    # idempotente
    assert hotreload.ensure_devtools_classpath(tmp_path / "cp") == base


def test_devtools_restart_include_override(tmp_path, monkeypatch):
    monkeypatch.setenv("DDT_DEVTOOLS_RESTART_INCLUDE", "/acme/.+")
    base = hotreload.ensure_devtools_classpath(tmp_path / "cp")
    assert (base / "META-INF/spring-devtools.properties").read_text(encoding="utf-8") == (
        "restart.include.ddt=/acme/.+\n")

def test_touch_trigger_and_ignored_by_needs_compile(tmp_path):
    project = make_project(tmp_path, None)
    os.utime(project / "pom.xml", (1000, 1000))
    touch(project / "target/classes/A.class", 2000)
    touch(project / "src/main/java/A.java", 1500)
    trigger = hotreload.touch_trigger(project)
    assert trigger == project / "target/classes/.reloadtrigger" and trigger.is_file()
    os.utime(trigger, (1, 1))  # un trigger viejo no debe forzar compilacion
    assert not hotreload.needs_compile(project)

def test_needs_restart_when_classes_newer_than_trigger(tmp_path):
    project = make_project(tmp_path, None)
    assert not hotreload.needs_restart(project)  # sin trigger: no reinicia
    touch(project / "target/classes/A.class", 2000)
    trigger = project / "target/classes/.reloadtrigger"
    touch(trigger, 3000)
    assert not hotreload.needs_restart(project)
    touch(project / "target/classes/A.class", 4000)  # IntelliJ recompila
    assert hotreload.needs_restart(project)
