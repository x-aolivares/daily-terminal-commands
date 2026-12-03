"""Orden de módulos, entorno de Java y ejecución de Maven."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from ..config import Settings, to_native_path
from .repos import Repo

CORE_MODULES = (
    "dependencies",
    "library",
    "parent",
    "cross-model-json",
    "model-domain",
)


def order_repos(repos: Sequence[Repo]) -> list[Repo]:
    """Core en orden estricto; el resto conserva el orden de entrada."""
    ordered: list[Repo] = []
    used: set[str] = set()

    for core in CORE_MODULES:
        for repo in repos:
            if repo.name in used:
                continue
            if core in repo.name:
                ordered.append(repo)
                used.add(repo.name)
                break

    ordered.extend(repo for repo in repos if repo.name not in used)
    return ordered


def find_mvn() -> str:
    """Busca Maven respetando DDT_MVN y MAVEN_HOME/M2_HOME.

    DDT_MVN sirve para apuntar a un `mvn`/`mvn.cmd` concreto sin tocar el PATH.
    """
    explicit = os.environ.get("DDT_MVN")
    if explicit:
        candidate = Path(to_native_path(explicit))
        if not candidate.exists():
            raise RuntimeError(f"DDT_MVN apunta a algo que no existe: {candidate}")
        return str(candidate)

    for variable in ("MAVEN_HOME", "M2_HOME"):
        home = os.environ.get(variable)
        if not home:
            continue
        for name in ("mvn.cmd", "mvn"):
            candidate = Path(to_native_path(home)) / "bin" / name
            if candidate.exists():
                return str(candidate)

    mvn = shutil.which("mvn") or shutil.which("mvn.cmd")
    if not mvn:
        raise RuntimeError("no encontré Maven (mvn) en el PATH. Instalalo o seteá DDT_MVN.")
    return mvn


def build_env(settings: Settings, *, spring_profile: str | None = None) -> dict[str, str]:
    """Entorno para lanzar Maven y apps Spring Boot."""
    env = os.environ.copy()

    if settings.java_home is not None:
        java_home = to_native_path(settings.java_home)
        env["JAVA_HOME"] = java_home
        env["PATH"] = f"{java_home}/bin{os.pathsep}{env.get('PATH', '')}"

    if settings.aws_profile:
        env["AWS_PROFILE"] = settings.aws_profile
    if settings.aws_region:
        env["AWS_REGION"] = settings.aws_region
    env["AWS_PAGER"] = ""
    env["SPRING_PROFILES_ACTIVE"] = spring_profile or settings.spring_profile
    return env


def validate_java(settings: Settings) -> None:
    """Valida el JAVA_HOME configurado antes de tocar poms o compilar."""
    if settings.java_home is None:
        if shutil.which("java") is None:
            raise RuntimeError("no encontré java en el PATH ni JAVA_HOME configurado")
        return

    java = settings.java_home / "bin" / ("java.exe" if os.name == "nt" else "java")
    if not java.exists():
        raise RuntimeError(
            f"JAVA_HOME inválido: no existe {java}. "
            "Configuralo en .env (JAVA_HOME=/c/...) o con DDT_JAVA_HOME."
        )


def run_maven(
    repo: Repo,
    *,
    goals: Sequence[str],
    env: Mapping[str, str],
    dry_run: bool = False,
) -> int:
    if dry_run:
        try:
            mvn = find_mvn()
        except RuntimeError:
            mvn = "mvn"
        print(f"  (dry-run) {' '.join([mvn, *goals])}  [cwd={repo.path}]")
        return 0

    mvn = find_mvn()
    command = [mvn, *goals]

    # Sin esto, al redirigir la salida el orden se mezcla: Python bufferiza y
    # Maven escribe directo a la consola.
    sys.stdout.flush()
    sys.stderr.flush()
    return subprocess.run(
        command,
        cwd=str(repo.path),
        env=dict(env),
    ).returncode
