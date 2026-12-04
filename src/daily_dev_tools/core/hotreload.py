"""Recarga en caliente de apps Spring Boot lanzadas con `mvn spring-boot:run`.

Idea: en vez de reconstruir cada app con Maven, `mrun --devtools` agrega el jar
de spring-boot-devtools al classpath de arranque (sin tocar ningun pom). Cuando
`mcompile` actualiza `target/classes` de un modulo, devtools reinicia solo esa
app, sin pasar por Maven.
"""
from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path
from xml.etree import ElementTree

from ..config import CONFIG_DIR, to_path
from .maven import find_mvn

DEVTOOLS_GROUP = "org.springframework.boot"
DEVTOOLS_ARTIFACT = "spring-boot-devtools"
BOOT_PARENT_ARTIFACT = "spring-boot-starter-parent"

# Maven: salta compilacion de tests y jacoco (spring-boot:run compila ambos).
FAST_FLAGS = ("-Dmaven.test.skip=true", "-Djacoco.skip=true")

# Boot 3 o anterior levanta LiveReload (puerto 35729) por defecto y varias apps se
# lo pelearian. En Boot 4 viene apagado y la propiedad esta deprecada (el
# properties-migrator la reporta como ERROR), asi que solo se aplica a Boot <= 3.
LIVERELOAD_OFF_ENV = {"SPRING_DEVTOOLS_LIVERELOAD_ENABLED": "false"}


# Maven escribe recursos y clases en tandas; sin disparador devtools reinicia una
# vez por tanda. Con trigger-file solo reinicia cuando `mcompile` toca este archivo,
# con la compilacion ya terminada.
TRIGGER_FILE = ".reloadtrigger"


def devtools_env(boot_version: str | None) -> dict[str, str]:
    """Variables extra para la app segun la version de Spring Boot."""
    env = {"SPRING_DEVTOOLS_RESTART_TRIGGERFILE": TRIGGER_FILE}
    major = re.match(r"(\d+)", boot_version or "")
    if major and int(major.group(1)) <= 3:
        env.update(LIVERELOAD_OFF_ENV)
    return env


def touch_trigger(project: Path) -> Path:
    """Toca target/classes/.reloadtrigger para que devtools reinicie la app."""
    import time

    trigger = project / "target" / "classes" / TRIGGER_FILE
    trigger.parent.mkdir(parents=True, exist_ok=True)
    trigger.write_text(f"{time.time()}\n", encoding="utf-8")
    return trigger

# Devtools carga target/classes en un classloader de reinicio y los jars en el
# base. Con las librerias de Yappy en el base, los @Configuration de la libreria
# (ej. ProviderConfig con @RefreshScope) quedan sin inyectar y la app no arranca.
# Este archivo, agregado al classpath, mete esos jars en el classloader de reinicio.
DEVTOOLS_CLASSPATH_DIR = CONFIG_DIR / "devtools-classpath"
DEFAULT_RESTART_INCLUDE = r"/com/yappy/.+\.jar"

_MAX_PARENT_DEPTH = 6
_IGNORED_FILES = {".DS_Store"}


def m2_repository() -> Path:
    override = os.environ.get("DDT_M2_REPO")
    return to_path(override) if override else Path.home() / ".m2" / "repository"


def _artifact_dir(group: str, artifact: str, version: str) -> Path:
    return m2_repository().joinpath(*group.split("."), artifact, version)


def _parent_of(pom: Path) -> tuple[str, str, str] | None:
    """(groupId, artifactId, version) del <parent> de un pom, o None."""
    try:
        root = ElementTree.parse(pom).getroot()
    except (OSError, ElementTree.ParseError):
        return None
    namespace = re.match(r"\{.*\}", root.tag)
    prefix = namespace.group(0) if namespace else ""
    parent = root.find(f"{prefix}parent")
    if parent is None:
        return None

    def text(tag: str) -> str:
        element = parent.find(f"{prefix}{tag}")
        return (element.text or "").strip() if element is not None else ""

    group, artifact, version = text("groupId"), text("artifactId"), text("version")
    return (group, artifact, version) if group and artifact and version else None


def spring_boot_version(project: Path) -> str | None:
    """Version de Spring Boot de un proyecto, siguiendo la cadena de <parent> en ~/.m2."""
    explicit = os.environ.get("DDT_DEVTOOLS_VERSION")
    if explicit:
        return explicit

    pom = project / "pom.xml"
    for _ in range(_MAX_PARENT_DEPTH):
        parent = _parent_of(pom)
        if parent is None:
            return None
        group, artifact, version = parent
        if artifact == BOOT_PARENT_ARTIFACT:
            return version
        pom = _artifact_dir(group, artifact, version) / f"{artifact}-{version}.pom"
    return None


def devtools_jar(version: str) -> Path:
    return _artifact_dir(DEVTOOLS_GROUP, DEVTOOLS_ARTIFACT, version) / (
        f"{DEVTOOLS_ARTIFACT}-{version}.jar"
    )


def ensure_devtools_jar(project: Path, *, env: Mapping[str, str]) -> Path:
    """Ruta del jar de devtools para la version de Boot del proyecto; lo baja si falta."""
    version = spring_boot_version(project)
    if version is None:
        raise RuntimeError(
            f"no pude deducir la version de Spring Boot de {project.name}. "
            "Define DDT_DEVTOOLS_VERSION (ej: 4.2.0)."
        )

    jar = devtools_jar(version)
    if jar.is_file():
        return jar

    artifact = f"{DEVTOOLS_GROUP}:{DEVTOOLS_ARTIFACT}:{version}"
    print(f"  descargando {artifact} ...")
    result = subprocess.run(
        [find_mvn(), "-B", "-q", "dependency:get", f"-Dartifact={artifact}"],
        cwd=str(project),
        env=dict(env),
    )
    if result.returncode != 0 or not jar.is_file():
        raise RuntimeError(f"no pude descargar {artifact} (mvn rc={result.returncode})")
    return jar


def restart_include() -> str:
    """Regex de jars que van al classloader de reinicio (DDT_DEVTOOLS_RESTART_INCLUDE)."""
    return os.environ.get("DDT_DEVTOOLS_RESTART_INCLUDE") or DEFAULT_RESTART_INCLUDE


def ensure_devtools_classpath(directory: Path | None = None) -> Path:
    """Directorio con META-INF/spring-devtools.properties (restart.include)."""
    base = directory or DEVTOOLS_CLASSPATH_DIR
    properties = base / "META-INF" / "spring-devtools.properties"
    # En .properties la barra invertida se escapa.
    content = "restart.include.ddt=" + restart_include().replace("\\", "\\\\") + "\n"
    if not properties.is_file() or properties.read_text(encoding="utf-8") != content:
        properties.parent.mkdir(parents=True, exist_ok=True)
        properties.write_text(content, encoding="utf-8")
    return base


def devtools_args(jar: Path, classpath_dir: Path | None = None) -> list[str]:
    """Argumento de `spring-boot:run` que agrega el jar (y la config de restart) al classpath."""
    elements = [str(jar)]
    if classpath_dir is not None:
        elements.append(str(classpath_dir))
    return [f"-Dspring-boot.run.additional-classpath-elements={','.join(elements)}"]


# ----------------------------------------------------------------- compilacion

def _newest_mtime(directory: Path) -> float:
    newest = 0.0
    if not directory.is_dir():
        return newest
    for current, _dirs, files in os.walk(directory):
        for name in files:
            if name in _IGNORED_FILES or name == TRIGGER_FILE:
                continue
            try:
                newest = max(newest, (Path(current) / name).stat().st_mtime)
            except OSError:
                continue
    return newest


def needs_restart(project: Path) -> bool:
    """True si target/classes cambio despues del ultimo disparo (ej. compilo IntelliJ).

    Sin disparo previo no se reinicia: la app arranco con lo que habia compilado.
    """
    trigger = project / "target" / "classes" / TRIGGER_FILE
    if not trigger.is_file():
        return False
    return _newest_mtime(project / "target" / "classes") > trigger.stat().st_mtime


def needs_compile(project: Path) -> bool:
    """True si hay fuentes mas nuevas que lo compilado en target/classes.

    No detecta archivos borrados; para eso usa `mcompile --all`.
    """
    classes = project / "target" / "classes"
    if not classes.is_dir():
        return True
    newest_source = _newest_mtime(project / "src" / "main")
    pom = project / "pom.xml"
    if pom.is_file():
        newest_source = max(newest_source, pom.stat().st_mtime)
    return newest_source > _newest_mtime(classes)
