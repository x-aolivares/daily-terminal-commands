"""Argumentos que se repiten entre comandos, definidos una sola vez.

Uso en un comando:

    @command("gfp", "...", args=[branch, checkout])
"""
from __future__ import annotations

import argparse


def target_branch(p: argparse.ArgumentParser) -> None:
    """Rama destino para crear el branch nuevo."""
    p.add_argument("target_branch", nargs="?", help="rama destino (default: la actual)")


def source_branch(p: argparse.ArgumentParser) -> None:
    """Rama origen para crear el branch nuevo."""
    p.add_argument("source_branch", nargs="?", help="rama origen (default: origin/HEAD)")


def create(p: argparse.ArgumentParser) -> None:
    p.add_argument("-b", "--create", action="store_true",
                   help="crea la rama (git checkout -b)")


def checkout(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--checkout",
        action="store_true",
        help="hace checkout de la rama antes de continuar",
    )


def remote(p: argparse.ArgumentParser) -> None:
    p.add_argument("--remote", default="origin", help="remoto (default: origin)")


def commits(p: argparse.ArgumentParser) -> None:
    p.add_argument("commits", nargs="+", help="sha(s) del commit")


def no_pull(p: argparse.ArgumentParser) -> None:
    p.add_argument("--no-pull", action="store_true", help="no hace pull previo")


def limit(p: argparse.ArgumentParser) -> None:
    p.add_argument("-n", type=int, default=10, help="cuántas líneas (default: 10)")


def path(p: argparse.ArgumentParser) -> None:
    """Ruta destino (positional, opcional)."""
    p.add_argument("path", nargs="?", default=None, help="ruta destino")

def setup(p: argparse.ArgumentParser) -> None:
    """Ejecucion del setup"""
    p.add_argument("setup", nargs="?", default=None, help="ruta destino")


# --------------------------------------------------------- comandos masivos

def repos_pattern(p: argparse.ArgumentParser) -> None:
    """Patrón regex para filtrar carpetas; acepta flag viejo o posicional."""
    p.add_argument(
        "pattern",
        nargs="?",
        default=None,
        help="regex sobre el nombre de la carpeta (ej: 'transaction-'); si se omite, todos",
    )
    p.add_argument(
        "--repos",
        "--search_repos_by",
        "--search-repos-by",
        dest="repos",
        default=None,
        help="regex sobre el nombre de la carpeta; si se omite, todos "
        "(alias de --search_repos_by)",
    )


def root_dir(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "-C", "--root", "--dir",
        dest="root",
        default=None,
        help="directorio base (default: el actual)",
    )


def new_version(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--version", "--new_version", "--new-version",
        dest="new_version",
        default="workspace",
        help="versión para pom.xml y properties (default: workspace)",
    )


def java_version(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--java-version",
        dest="java_version",
        default=None,
        help="versión de Java para maven.compiler.* (default: JAVA_VERSION o 25)",
    )


def dry_run(p: argparse.ArgumentParser) -> None:
    p.add_argument("--dry-run", action="store_true", help="muestra qué haría, sin tocar nada")


def force(p: argparse.ArgumentParser) -> None:
    p.add_argument("--force", action="store_true", help="fuerza la operación")


def work_branch(p: argparse.ArgumentParser, *, required: bool = False) -> None:
    p.add_argument(
        "--work-branch", "--work_branch", "--desired_local_branch",
        dest="work_branch",
        required=required,
        default=None,
        help="rama local de trabajo",
    )


def release_branch(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--release-branch", "--release_branch",
        dest="release_branch",
        default=None,
        help="rama release preferida (si existe en origin)",
    )


def default_branch(p: argparse.ArgumentParser, default: str = "master") -> None:
    p.add_argument(
        "--default-branch", "--default_branch",
        dest="default_branch",
        default=default,
        help=f"rama base/fallback (default: {default})",
    )


def update_from(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--update-from", "--update_from", "--update_from_branch", "--release",
        dest="update_from",
        default=None,
        help="rama remota preferida a traer",
    )


def timeout(p: argparse.ArgumentParser, default: int = 300) -> None:
    p.add_argument(
        "--timeout",
        type=int,
        default=default,
        help=f"segundos de espera por app (default: {default})",
    )


def logs_dir(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--logs",
        dest="logs",
        default=None,
        help="directorio de logs (default: <root>/.run-apps)",
    )


def no_stash(p: argparse.ArgumentParser) -> None:
    p.add_argument("--no-stash", action="store_true", help="no hace stash; falla si hay cambios")


def resolve_stash(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--resolve-stash",
        choices=("abort", "theirs", "ours"),
        default="abort",
        help="qué hacer si el stash conflictúa (default: abort, conserva el stash)",
    )


def abort_on_conflict(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--abort-on-conflict",
        action="store_true",
        help="aborta el merge y restaura el stash si hay conflictos",
    )


def profile(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--profile",
        default=None,
        help="SPRING_PROFILES_ACTIVE (default: el del .env)",
    )
