"""mbump / mbuild — versiones y compilación de módulos Maven.

Responsabilidades separadas:
  mbump  -> solo reescribe los pom.xml (versiones y properties)
  mbuild -> solo ejecuta `mvn clean install` en orden de dependencia

`mbump` no compila y `mbuild` no toca poms. Si querés hacer las dos cosas,
encadenalas explícitamente:

    mbump "interbanking-" && mbuild "interbanking-"
"""
from __future__ import annotations

import argparse
from pathlib import Path

from ..config import load_settings, resolve_path
from ..core import maven
from ..core.pom import bump_pom
from ..core.report import Report, Result, Status
from ..core.repos import PatternError, Repo, compile_pattern, discover
from ..params import (
    dry_run,
    java_version,
    new_version,
    repos_pattern,
    root_dir,
)
from ..registry import command


# --------------------------------------------------------------- argumentos

def mbump_args(p: argparse.ArgumentParser) -> None:
    repos_pattern(p)
    new_version(p)
    java_version(p)
    root_dir(p)
    dry_run(p)


def mbuild_args(p: argparse.ArgumentParser) -> None:
    repos_pattern(p)
    root_dir(p)
    dry_run(p)
    p.add_argument("--tests", action="store_true", help="no agrega -DskipTests")
    p.add_argument(
        "--keep-going",
        action="store_true",
        help="sigue con los demás módulos si uno falla",
    )


# ------------------------------------------------------------------ helpers

def _pattern(a) -> object:
    if a.repos and a.pattern and a.repos != a.pattern:
        raise SystemExit("pasá el patrón una sola vez (posicional o --repos)")
    raw = a.repos or a.pattern or ".*"
    try:
        return compile_pattern(raw)
    except PatternError as exc:
        raise SystemExit(str(exc)) from exc


def _root(a) -> Path:
    return resolve_path(a.root) or Path.cwd().resolve()


def _repos(a) -> tuple[Path, list[Repo]]:
    root = _root(a)
    try:
        found = discover(root, _pattern(a), require_pom=True)
    except FileNotFoundError as exc:
        raise SystemExit(str(exc)) from exc
    return root, maven.order_repos(found)


def _print_modules(root: Path, repos: list[Repo]) -> None:
    print("=" * 58)
    print(f"📁 Directorio: {root}")
    print(f"📋 Módulos a procesar en orden ({len(repos)}):")
    for index, repo in enumerate(repos, start=1):
        print(f"  {index}. {repo.name}")
    print("=" * 58)


def _version(a) -> str:
    return a.new_version or "workspace"


def _java_version(a) -> str:
    return a.java_version or load_settings().java_version


def _print_changes(changes, dry_run_mode: bool) -> None:
    prefix = "cambiaría" if dry_run_mode else "actualizado"
    for change in changes:
        print(f"    {prefix} {change.property}: {change.old} -> {change.new}")


# ---------------------------------------------------------------- comandos

@command(
    "mbump",
    "actualiza versiones y properties en los pom.xml (sin compilar)",
    args=[mbump_args],
)
def mbump(a) -> int:
    settings = load_settings()
    if not settings.pom_version_properties:
        raise SystemExit(
            "POM_VERSION_PROPERTIES no está definido. "
            "Configurarlo en .env (separado por comas o espacios)."
        )
    version = _version(a)
    java = _java_version(a)
    root, repos = _repos(a)

    if not repos:
        print(f"⚠️  No hay módulos con pom.xml que coincidan en {root}")
        return 0

    _print_modules(root, repos)
    print(f"☕ Java: {java}  ·  versión: {version}")
    print()

    report = Report("Versiones")
    for repo in repos:
        print(f"📄 {repo.name}")
        try:
            changes = bump_pom(
                repo.pom,
                version=version,
                java_version=java,
                properties=settings.pom_version_properties,
                dry_run=a.dry_run,
            )
        except OSError as exc:
            report.add(Result(repo.name, Status.FAIL, str(exc)))
            print(f"  ❌ {exc}")
            continue

        if not changes:
            report.add(Result(repo.name, Status.SKIP, "sin cambios"))
            print("  ↪ sin cambios")
            continue

        _print_changes(changes, a.dry_run)
        report.add(
            Result(
                repo.name,
                Status.DRY if a.dry_run else Status.OK,
                f"{len(changes)} cambio(s)",
            )
        )

    report.print_summary()
    return report.exit_code()


@command(
    "mbuild",
    "compila e instala con Maven los módulos que matcheen un patrón",
    args=[mbuild_args],
)
def mbuild(a) -> int:
    settings = load_settings()
    root, repos = _repos(a)

    if not repos:
        print(f"⚠️  No hay módulos con pom.xml que coincidan en {root}")
        return 0

    if not a.dry_run:
        try:
            maven.validate_java(settings)
            maven.find_mvn()
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from exc

    goals = ["clean", "install", *([] if a.tests else ["-DskipTests"])]
    env = maven.build_env(settings)

    _print_modules(root, repos)
    print(f"☕ Java: {settings.java_home or '[JAVA_HOME del proceso]'}")
    print(f"🔨 Maven: {' '.join(goals)}")
    print()

    if a.dry_run:
        for repo in repos:
            maven.run_maven(repo, goals=goals, env=env, dry_run=True)
        return 0

    report = Report("Build")
    for index, repo in enumerate(repos, start=1):
        print("-" * 58)
        print(f"🔨 Compilando ({index}/{len(repos)}): {repo.name}")
        print("-" * 58)
        try:
            rc = maven.run_maven(repo, goals=goals, env=env)
        except (OSError, RuntimeError) as exc:
            print(f"❌ {repo.name}: {exc}")
            report.add(Result(repo.name, Status.FAIL, str(exc)))
            if not a.keep_going:
                break
            continue

        if rc:
            print(f"❌ Falló {repo.name} (rc={rc})")
            report.add(Result(repo.name, Status.FAIL, f"mvn rc={rc}"))
            if not a.keep_going:
                break
        else:
            print(f"✅ {repo.name} instalado")
            report.add(Result(repo.name, Status.OK, "instalado"))

    report.print_summary()
    return report.exit_code()
