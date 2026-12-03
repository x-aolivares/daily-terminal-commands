"""gaw-all / gsync-all — operaciones sobre todos los repos de un workspace."""
from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

from ..config import load_settings, resolve_path
from ..core.report import Report, Result, Status
from ..core.repos import PatternError, Repo, compile_pattern, discover
from ..git import (
    branch_exists,
    capture_in,
    fetch_branch,
    git_in,
    is_valid_branch,
    remote_branch_exists,
    run_git,
)
from ..params import (
    abort_on_conflict,
    default_branch,
    dry_run,
    force,
    no_stash,
    release_branch,
    repos_pattern,
    resolve_stash,
    root_dir,
    update_from,
    work_branch,
)
from ..registry import command


# --------------------------------------------------------------- argumentos

def gaw_all_args(p: argparse.ArgumentParser) -> None:
    repos_pattern(p)
    work_branch(p, required=True)
    release_branch(p)
    default_branch(p, "master")
    p.add_argument("--from", "--from-dir", dest="from_dir", default=None,
                   help="workspace de repos (default: WORKSPACE_PATH)")
    p.add_argument("--to", "--to-dir", dest="to_dir", default=None,
                   help="destino de worktrees (default: WORKTREE_PATH)")
    p.add_argument("--remote", default="origin", help="remoto (default: origin)")
    dry_run(p)
    force(p)


def gsync_all_args(p: argparse.ArgumentParser) -> None:
    repos_pattern(p)
    update_from(p)
    work_branch(p)
    default_branch(p, "development")
    root_dir(p)
    no_stash(p)
    resolve_stash(p)
    abort_on_conflict(p)
    dry_run(p)
    p.add_argument("--remote", default="origin", help="remoto (default: origin)")
    p.add_argument("--log", dest="log_file", default=None,
                   help="archivo de log (default: <root>/sync-all.log)")


# ------------------------------------------------------------------ helpers

def _pattern(a, *, default: str | None):
    if a.repos and a.pattern and a.repos != a.pattern:
        raise SystemExit("pasá el patrón una sola vez (posicional o --repos)")
    raw = a.repos or a.pattern or default
    if not raw:
        raise SystemExit("falta el patrón de repos: pasalo posicional o con --repos")
    try:
        return compile_pattern(raw)
    except PatternError as exc:
        raise SystemExit(str(exc)) from exc


def _discover(root: Path, pattern, *, require_git: bool) -> list[Repo]:
    try:
        return discover(root, pattern, require_git=require_git)
    except FileNotFoundError as exc:
        raise SystemExit(str(exc)) from exc


def _say(message: str, *, err: bool = False) -> None:
    print(message, file=sys.stderr if err else sys.stdout)


# ------------------------------------------------------------------ gaw-all

def _pick_source(
    repo: Repo,
    *,
    remote: str,
    release: str | None,
    default: str,
    dry_run_mode: bool,
) -> str | None:
    def exists(branch: str) -> bool:
        if dry_run_mode:
            return remote_branch_exists(str(repo.path), remote, branch)
        return fetch_branch(str(repo.path), remote, branch) and branch_exists(
            str(repo.path), branch, remote=remote
        )

    if release:
        _say(f"   Buscando '{release}' en {remote}...")
        if exists(release):
            _say(f"   ✔ Rama release encontrada: {remote}/{release}")
            return f"{remote}/{release}"
        _say(f"   ⚠️  La rama release '{release}' no existe en {remote}.")

    _say(f"   Intentando fallback a '{default}'...")
    if exists(default):
        _say(f"   ✔ Usando rama default: {remote}/{default}")
        return f"{remote}/{default}"

    _say(f"   ❌ Ni '{release}' ni '{default}' existen en {remote}", err=True)
    return None


@command(
    "gaw-all",
    "crea worktrees de todos los repos que matcheen un patrón",
    args=[gaw_all_args],
)
def gaw_all(a) -> int:
    settings = load_settings()
    pattern = _pattern(a, default=".*")

    from_root = resolve_path(a.from_dir) or settings.workspace_path or Path.cwd()
    to_root = resolve_path(a.to_dir) or settings.worktree_path

    if not is_valid_branch(a.work_branch):
        raise SystemExit(f"nombre de rama inválido: {a.work_branch}")

    repos = _discover(from_root, pattern, require_git=True)
    if not repos:
        print(f"⚠️  No hay repos git que coincidan con '{pattern.pattern}' en {from_root}")
        return 0

    print("=" * 42)
    print(f"🎯 Work branch:      {a.work_branch}")
    print(f"🔍 Filtro repos:     {pattern.pattern}")
    print(f"📦 Release branch:   {a.release_branch or '[No especificado]'}")
    print(f"🛡️  Default branch:   {a.default_branch}")
    print(f"📁 Origen:           {from_root}")
    print(f"📁 Destino:          {to_root / a.work_branch}")
    print(f"Repositorios encontrados ({len(repos)}):")
    for repo in repos:
        print(f"  - {repo.name}")
    print("=" * 42)

    report = Report("Worktrees")
    for repo in repos:
        target = to_root / a.work_branch / repo.name
        print()
        print(f">>> Procesando: {repo.name}")

        if a.dry_run:
            source = _pick_source(
                repo,
                remote=a.remote,
                release=a.release_branch,
                default=a.default_branch,
                dry_run_mode=True,
            )
            if source is None:
                report.add(Result(repo.name, Status.FAIL, "sin rama base"))
                continue
            action = "enlazaría" if branch_exists(str(repo.path), a.work_branch) else "crearía"
            print(f"   ℹ {action} {target} desde {source}")
            report.add(Result(repo.name, Status.DRY, f"{action} desde {source}"))
            continue

        run_git(str(repo.path), "worktree", "prune")

        if target.exists():
            if (target / ".git").exists():
                print(f"   ↪ [YA EXISTE] {target}")
                report.add(Result(repo.name, Status.SKIP, "worktree existente"))
                continue
            if not a.force:
                print(
                    f"   ❌ La carpeta existe y no es un worktree: {target} "
                    "(usá --force para borrarla)",
                    file=sys.stderr,
                )
                report.add(Result(repo.name, Status.FAIL, "carpeta huérfana"))
                continue
            print(f"   ⚠️  Borrando carpeta huérfana: {target}")
            try:
                shutil.rmtree(target)
            except OSError as exc:
                print(f"   ❌ No se pudo borrar {target}: {exc}", file=sys.stderr)
                report.add(Result(repo.name, Status.FAIL, f"no se pudo borrar: {exc}"))
                continue

        source = _pick_source(
            repo,
            remote=a.remote,
            release=a.release_branch,
            default=a.default_branch,
            dry_run_mode=False,
        )
        if source is None:
            report.add(Result(repo.name, Status.FAIL, "sin rama base"))
            continue

        target.parent.mkdir(parents=True, exist_ok=True)
        if branch_exists(str(repo.path), a.work_branch):
            print(f"   ℹ La rama local '{a.work_branch}' ya existe, enlazando worktree...")
            rc = git_in(
                str(repo.path), "worktree", "add", str(target), a.work_branch
            )
        else:
            print(f"   🌱 Creando '{a.work_branch}' desde {source}...")
            rc = git_in(
                str(repo.path), "worktree", "add", "-b", a.work_branch,
                str(target), source,
            )

        if rc:
            print(f"   ❌ No se pudo crear el worktree en {target}", file=sys.stderr)
            report.add(Result(repo.name, Status.FAIL, f"git rc={rc}"))
        else:
            print(f"   ✅ Worktree creado en {target}")
            report.add(Result(repo.name, Status.OK, "creado"))

    report.print_summary()
    return report.exit_code()


# ---------------------------------------------------------------- gsync-all

class _Log:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")

    def add(self, project: str, message: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}] [{project}] {message}"
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(line + "\n")


def _sync_repo(repo: Repo, a, log: _Log) -> tuple[Status, str]:
    def say(message: str, *, err: bool = False) -> None:
        _say(message, err=err)
        log.add(repo.name, message)

    remote = a.remote
    work_branch_name = a.work_branch
    default = a.default_branch
    source = a.update_from or default

    result = run_git(str(repo.path), "fetch", remote, "--prune")
    if result.returncode:
        say(f"❌ 'git fetch' falló en {remote}", err=True)
        if result.stderr.strip():
            log.add(repo.name, result.stderr.strip())
        return Status.FAIL, "fetch falló"

    current = capture_in(str(repo.path), "branch", "--show-current")
    if not current:
        current = capture_in(str(repo.path), "rev-parse", "--abbrev-ref", "HEAD")

    if work_branch_name and current != work_branch_name:
        if a.dry_run:
            current = work_branch_name
        elif branch_exists(str(repo.path), work_branch_name):
            result = run_git(
                str(repo.path), "checkout", "-q", "--ignore-other-worktrees",
                work_branch_name,
            )
            if result.returncode:
                result = run_git(str(repo.path), "checkout", "-q", work_branch_name)
            if result.returncode:
                say(f"❌ No se pudo cambiar a '{work_branch_name}'", err=True)
                return Status.FAIL, "checkout falló"
            current = work_branch_name
        else:
            result = run_git(str(repo.path), "checkout", "-q", "-b", work_branch_name)
            if result.returncode:
                say(f"❌ No se pudo crear '{work_branch_name}'", err=True)
                return Status.FAIL, "checkout -b falló"
            current = work_branch_name

    if not branch_exists(str(repo.path), source, remote=remote):
        if source != default:
            say(f"⚠️  '{source}' no existe en remoto -> fallback a '{remote}/{default}'")
            source = default
        if not branch_exists(str(repo.path), source, remote=remote):
            say(f"❌ '{source}' no existe en {remote}", err=True)
            return Status.FAIL, "rama remota no existe"

    dirty = bool(capture_in(str(repo.path), "status", "--porcelain"))
    if dirty and a.no_stash:
        say("❌ Hay cambios sin commitear y se pasó --no-stash", err=True)
        return Status.FAIL, "cambios sin commitear"

    if a.dry_run:
        extra = " (con stash)" if dirty else ""
        say(f"ℹ {current} <- {remote}/{source}{extra}")
        return Status.DRY, f"{current} <- {remote}/{source}"

    stashed = False
    if dirty:
        result = run_git(
            str(repo.path), "stash", "push", "-u", "-q",
            "-m", f"sync-all {time.strftime('%Y-%m-%d_%H:%M:%S')}",
        )
        if result.returncode:
            say("❌ 'git stash' falló", err=True)
            return Status.FAIL, "stash falló"
        stashed = True
        say("ℹ Cambios guardados en stash")

    say(f"Fusionando '{remote}/{source}' en '{current}'...")
    result = run_git(str(repo.path), "merge", "--no-edit", f"{remote}/{source}")
    if result.returncode:
        conflicts = capture_in(
            str(repo.path), "diff", "--name-only", "--diff-filter=U"
        ).splitlines()
        say(f"❌ Conflicto o error al fusionar '{remote}/{source}'", err=True)
        for file in conflicts:
            say(f"   {file}", err=True)

        if a.abort_on_conflict:
            run_git(str(repo.path), "merge", "--abort")
            if stashed:
                pop = run_git(str(repo.path), "stash", "pop", "-q")
                if pop.returncode:
                    say("⚠️  No se pudo restaurar el stash; queda en 'git stash list'", err=True)
            return Status.FAIL, "conflicto (merge abortado)"

        suffix = " (stash conservado)" if stashed else ""
        return Status.FAIL, f"conflicto (merge sin resolver){suffix}"

    if stashed:
        pop = run_git(str(repo.path), "stash", "pop", "-q")
        if pop.returncode:
            conflicts = capture_in(
                str(repo.path), "diff", "--name-only", "--diff-filter=U"
            ).splitlines()

            if conflicts and a.resolve_stash in ("theirs", "ours"):
                for file in conflicts:
                    run_git(
                        str(repo.path), "checkout",
                        f"--{a.resolve_stash}", "--", file,
                    )
                    run_git(str(repo.path), "reset", "-q", "--", file)
                run_git(str(repo.path), "stash", "drop", "-q")
                say(
                    f"⚠️  Conflictos de stash resueltos a favor de '{a.resolve_stash}': "
                    f"{', '.join(conflicts)}"
                )
            else:
                say(
                    "⚠️  'git stash pop' falló; los cambios quedan en 'git stash list'",
                    err=True,
                )
                return Status.FAIL, "stash no restaurado"

    say(f"✔ OK ({current} <- {remote}/{source})")
    return Status.OK, f"{current} <- {remote}/{source}"


@command(
    "gsync-all",
    "sincroniza todos los repos que matcheen un patrón",
    args=[gsync_all_args],
)
def gsync_all(a) -> int:
    pattern = _pattern(a, default=".*")
    root = resolve_path(a.root) or Path.cwd().resolve()
    repos = _discover(root, pattern, require_git=True)

    if not repos:
        print(f"⚠️  No hay repos git que coincidan con '{pattern.pattern}' en {root}")
        return 0

    log_path = resolve_path(a.log_file, base=root) if a.log_file else root / "sync-all.log"
    try:
        log = _Log(log_path)
    except OSError as exc:
        raise SystemExit(f"no se pudo crear el log {log_path}: {exc}") from exc

    print("=" * 42)
    print(f"📁 Directorio base:   {root}")
    print(f"🔍 Filtro repos:      {pattern.pattern}")
    print(f"🎯 Rama local:        {a.work_branch or '[Mantener rama actual]'}")
    print(f"📥 Rama a traer:      {a.update_from or a.default_branch}")
    print(f"🛡️  Rama default:      {a.default_branch}")
    print(f"📝 Log:               {log_path}")
    print(f"Repositorios a sincronizar ({len(repos)}):")
    for repo in repos:
        print(f"  - {repo.name}")
    print("=" * 42)

    report = Report("Sync")
    for repo in repos:
        print()
        print(f">>> Sincronizando: {repo.name}")
        status, detail = _sync_repo(repo, a, log)
        report.add(Result(repo.name, status, detail))

    report.print_summary()
    return report.exit_code()
