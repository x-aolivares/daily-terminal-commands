"""mlocal - ajustes locales de prueba, aplicados (o revertidos) de forma quirurgica.

Pasos (cada uno toca solo sus claves; ver `--only` / `--skip`):
  profile   spring.profiles.active=dev en application.properties
  parent    <parent> interno del pom.xml en `workspace`
  port      server.port=${service_port de .circleci/parameters.json}
  db        jdbc locales al 3306, datasource.username/password=root
  password  setPassword(getSecretPassword()) -> setPassword(dataSourcePassword)
  aws       aws.region=<AWS_REGION> y aws.parameter-store.enable=true
  hosts     hosts externos a https://localhost + puerto real de Parameter Store
  ide       configuraciones Remote JVM Debug de IntelliJ (+ Compound `debug-all`),
            con los mismos puertos que `mrun --debug`

Nada se commitea. `mlocal --revert` restaura los originales guardados.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from ..config import CONFIG_DIR, _env_file_values, _setting, load_settings
from ..core import local
from ..core.report import Report, Result, Status
from ..core.repos import has_main_class
from ..params import dry_run, force, new_version, repos_pattern, root_dir
from ..registry import command
from .build import _repos

STATE_FILE = CONFIG_DIR / "mlocal-state.json"


def mlocal_args(p: argparse.ArgumentParser) -> None:
    repos_pattern(p)
    root_dir(p)
    new_version(p)
    dry_run(p)
    force(p)
    p.add_argument("--debug-port", dest="debug_port", type=int, default=local.DEFAULT_DEBUG_PORT,
                   help="primer puerto JDWP para el paso ide; igual que en mrun (default: 5005)")
    p.add_argument("--only", default=None,
                   help=f"solo estos pasos, separados por coma ({', '.join(local.STEPS)})")
    p.add_argument("--skip", default=None, help="omite estos pasos, separados por coma")
    p.add_argument("--revert", action="store_true",
                   help="restaura los archivos originales guardados por mlocal")


def _split(raw: str | None) -> list[str]:
    return [s.strip() for s in (raw or "").split(",") if s.strip()]


def _steps(a) -> tuple[str, ...]:
    only, skip = _split(a.only), _split(a.skip)
    unknown = [s for s in (*only, *skip) if s not in local.STEPS]
    if unknown:
        raise SystemExit(f"pasos desconocidos: {', '.join(unknown)} (validos: {', '.join(local.STEPS)})")
    chosen = only or list(local.STEPS)
    return tuple(s for s in local.STEPS if s in chosen and s not in skip)


def _port_keys() -> dict[str, str]:
    keys = dict(local.DEFAULT_PORT_KEYS)
    keys.update(local.parse_port_keys(_setting(_env_file_values(), "LOCAL_PORT_KEYS", "")))
    return keys


def _debug_apps(repos) -> list[str]:
    """Apps en el mismo orden en que `mrun --debug` les asigna puerto."""
    return sorted(r.name for r in repos if has_main_class(r.path))


def _rel(repo_path: Path, path: Path) -> str:
    try:
        return str(path.relative_to(repo_path)).replace("\\", "/")
    except ValueError:
        return str(path)


@command(
    "mlocal",
    "aplica (o revierte con --revert) los ajustes locales de prueba en los servicios",
    args=[mlocal_args],
)
def mlocal(a) -> int:
    root, repos = _repos(a)
    if not repos:
        print(f"No hay proyectos con pom.xml que coincidan en {root}")
        return 0

    state = local.load_state(STATE_FILE)
    report = Report("Ajustes locales" if not a.revert else "Revertir ajustes locales")

    if a.revert:
        for repo in repos:
            print(f"> {repo.name}")
            results = local.revert_repo(repo.path, state, force=a.force, dry_run=a.dry_run)
            if not results:
                report.add(Result(repo.name, Status.SKIP, "nada que revertir"))
                print("  nada que revertir")
                continue
            for path, status, detail in results:
                print(f"  {'ok' if status == 'OK' else '--'} {_rel(repo.path, path)}: {detail}")
            skipped = [r for r in results if r[1] != "OK"]
            report.add(Result(repo.name, Status.DRY if a.dry_run else (Status.SKIP if skipped else Status.OK),
                              f"{len(results) - len(skipped)} restaurado(s), {len(skipped)} omitido(s)"))
        ide_results = local.revert_ide(root, _debug_apps(repos), state, force=a.force, dry_run=a.dry_run)
        if ide_results:
            print("> IntelliJ (.idea/runConfigurations)")
            for path, status, detail in ide_results:
                print(f"  {'ok' if status == 'OK' else '--'} {path.name}: {detail}")
            skipped = [r for r in ide_results if r[1] != "OK"]
            report.add(Result("IntelliJ", Status.DRY if a.dry_run else (Status.SKIP if skipped else Status.OK),
                              f"{len(ide_results) - len(skipped)} restaurado(s), {len(skipped)} omitido(s)"))
        if not a.dry_run:
            local.save_state(STATE_FILE, state)
        report.print_summary()
        return report.exit_code()

    steps = _steps(a)
    settings = load_settings()
    port_keys = _port_keys()
    print(f"Pasos: {', '.join(steps)}  |  perfil: {settings.spring_profile}  |  "
          f"region: {settings.aws_region}  |  parent: {a.new_version}")
    print()

    for repo in repos:
        print(f"> {repo.name}")
        edits, warnings = local.plan_repo(
            repo.path,
            steps,
            profile=settings.spring_profile,
            region=settings.aws_region,
            version=a.new_version,
            port_keys=port_keys,
        )
        for warning in warnings:
            print(f"  AVISO {warning}")
        if not edits:
            report.add(Result(repo.name, Status.SKIP, "sin cambios"))
            print("  sin cambios")
            continue

        total = 0
        for edit in edits:
            print(f"  {_rel(repo.path, edit.path)}")
            for change in edit.changes:
                total += 1
                print(f"    [{change.step}] {change.key}: {change.old} -> {change.new}")
        if not a.dry_run:
            try:
                local.write_edits(edits, state)
            except OSError as exc:
                report.add(Result(repo.name, Status.FAIL, str(exc)))
                print(f"  ERROR {exc}")
                continue
        report.add(Result(repo.name, Status.DRY if a.dry_run else Status.OK, f"{total} cambio(s)"))

    if "ide" in steps:
        print("> IntelliJ (.idea/runConfigurations)")
        edits, warnings = local.plan_ide(root, _debug_apps(repos), a.debug_port)
        for warning in warnings:
            print(f"  AVISO {warning}")
        if not edits:
            if not warnings:
                report.add(Result("IntelliJ", Status.SKIP, "sin cambios"))
                print("  sin cambios")
        else:
            for edit in edits:
                print(f"  {edit.path.name}")
                for change in edit.changes:
                    print(f"    [{change.step}] {change.old} {change.new}")
            if not a.dry_run:
                try:
                    local.write_edits(edits, state)
                except OSError as exc:
                    report.add(Result("IntelliJ", Status.FAIL, str(exc)))
                    print(f"  ERROR {exc}")
                    edits = []
            if edits:
                report.add(Result("IntelliJ", Status.DRY if a.dry_run else Status.OK,
                                  f"{len(edits)} archivo(s)"))

    if not a.dry_run:
        local.save_state(STATE_FILE, state)
    report.print_summary()
    return report.exit_code()
