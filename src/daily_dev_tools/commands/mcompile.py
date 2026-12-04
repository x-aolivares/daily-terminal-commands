"""mcompile - compila solo los modulos con cambios para que devtools reinicie esas apps.

Pensado para usarse con `mrun --devtools`: actualiza `target/classes` de cada
modulo cambiado y devtools reinicia unicamente esa app, sin pasar por el ciclo
completo de Maven. Si el cambio esta en una libreria (jar), usa `mbuild`.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from ..config import load_settings, resolve_path
from ..core import hotreload, maven
from ..core.report import Report, Result, Status
from ..core.repos import PatternError, Repo, compile_pattern, discover
from ..params import dry_run, repos_pattern, root_dir
from ..registry import command


def mcompile_args(p: argparse.ArgumentParser) -> None:
    repos_pattern(p)
    root_dir(p)
    dry_run(p)
    p.add_argument(
        "--all",
        action="store_true",
        help="compila todos los que matcheen, aunque no se detecten cambios",
    )
    p.add_argument(
        "--keep-going",
        action="store_true",
        help="sigue con los demas modulos si uno falla",
    )


def _pattern(a):
    if a.repos and a.pattern and a.repos != a.pattern:
        raise SystemExit("pasa el patron una sola vez (posicional o --repos)")
    raw = a.repos or a.pattern or ".*"
    try:
        return compile_pattern(raw)
    except PatternError as exc:
        raise SystemExit(str(exc)) from exc


def _targets(a, root: Path) -> list[Repo]:
    try:
        return discover(root, _pattern(a), require_pom=True, require_main=True)
    except FileNotFoundError as exc:
        raise SystemExit(str(exc)) from exc


@command(
    "mcompile",
    "compila solo los modulos con cambios (con mrun --devtools reinicia esas apps)",
    args=[mcompile_args],
)
def mcompile(a) -> int:
    settings = load_settings()
    root = resolve_path(a.root) or Path.cwd().resolve()
    repos = _targets(a, root)

    if not repos:
        print(f"No hay apps Spring Boot que coincidan en {root}")
        return 0

    report = Report("Compilacion")
    pending: list[Repo] = []
    for repo in repos:
        if a.all or hotreload.needs_compile(repo.path):
            pending.append(repo)
        elif hotreload.needs_restart(repo.path):
            # Compilado por fuera (IntelliJ): solo falta avisarle a devtools.
            if not a.dry_run:
                hotreload.touch_trigger(repo.path)
            print(f"{repo.name}: target/classes cambio fuera de mcompile; reinicio")
            report.add(Result(repo.name, Status.DRY if a.dry_run else Status.OK,
                              "ya compilado; devtools reinicia la app"))
        else:
            report.add(Result(repo.name, Status.SKIP, "sin cambios"))

    if not pending:
        print("Nada que compilar: target/classes esta al dia.")
        report.print_summary()
        return 0

    if not a.dry_run:
        try:
            maven.validate_java(settings)
            maven.find_mvn()
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from exc

    goals = ["-B", "-q", "compile", *hotreload.FAST_FLAGS]
    env = maven.build_env(settings)

    print(f"Compilar ({len(pending)}): {', '.join(r.name for r in pending)}")
    print()
    for index, repo in enumerate(pending, start=1):
        print(f"[{index}/{len(pending)}] {repo.name}")
        try:
            rc = maven.run_maven(repo, goals=goals, env=env, dry_run=a.dry_run)
        except (OSError, RuntimeError) as exc:
            print(f"  ERROR {exc}")
            report.add(Result(repo.name, Status.FAIL, str(exc)))
            if not a.keep_going:
                break
            continue

        if a.dry_run:
            report.add(Result(repo.name, Status.DRY, "compilaria"))
        elif rc:
            print(f"  fallo la compilacion (rc={rc})")
            report.add(Result(repo.name, Status.FAIL, f"mvn rc={rc}"))
            if not a.keep_going:
                break
        else:
            hotreload.touch_trigger(repo.path)
            report.add(Result(repo.name, Status.OK, "compilado; devtools reinicia la app"))

    report.print_summary()
    return report.exit_code()
