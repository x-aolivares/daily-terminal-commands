"""mrun / mstop / mstatus — apps Spring Boot levantadas con Maven."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from ..config import load_settings, resolve_path
from ..core import hotreload, maven
from ..core.apps import (
    AppProcess,
    LaunchOptions,
    StateStore,
    find_running,
    format_elapsed,
    free_debug_port,
    is_alive,
    java_processes,
    start_app,
    stop_app,
    wait_ready,
)
from ..core.report import Report, Result, Status
from ..core.repos import PatternError, compile_pattern, discover
from ..params import (
    dry_run,
    force,
    logs_dir,
    profile,
    repos_pattern,
    root_dir,
    timeout,
)
from ..registry import command


# --------------------------------------------------------------- argumentos

def mrun_args(p: argparse.ArgumentParser) -> None:
    repos_pattern(p)
    timeout(p, 300)
    root_dir(p)
    logs_dir(p)
    profile(p)
    dry_run(p)
    force(p)
    p.add_argument(
        "--debug",
        action="store_true",
        help="levanta cada app con un puerto JDWP para adjuntar IntelliJ",
    )
    p.add_argument(
        "--debug-port",
        type=int,
        default=5005,
        metavar="N",
        help="primer puerto JDWP; se incrementa por app (default: 5005)",
    )
    p.add_argument(
        "--devtools",
        action="store_true",
        help="agrega spring-boot-devtools al classpath (sin tocar poms): `mcompile` "
        "reinicia solo la app cambiada",
    )
    p.add_argument(
        "--fast",
        action="store_true",
        help="Maven sin compilar tests ni jacoco (-Dmaven.test.skip -Djacoco.skip)",
    )
    p.add_argument(
        "--reload",
        action="store_true",
        help="detiene y relanza cada app con la misma config de su ultimo mrun "
        "(debug, puerto, devtools, fast, perfil); ignora esas flags",
    )


def mstop_args(p: argparse.ArgumentParser) -> None:
    repos_pattern(p)
    root_dir(p)
    logs_dir(p)
    force(p)


def mstatus_args(p: argparse.ArgumentParser) -> None:
    repos_pattern(p)
    root_dir(p)
    logs_dir(p)


# ------------------------------------------------------------------ helpers

def _pattern(a, *, default: str | None):
    if a.repos and a.pattern and a.repos != a.pattern:
        raise SystemExit("pasá el patrón una sola vez (posicional o --repos)")
    raw = a.repos or a.pattern or default
    if not raw:
        raise SystemExit("falta el patrón de apps: pasalo posicional o con --repos")
    try:
        return compile_pattern(raw)
    except PatternError as exc:
        raise SystemExit(str(exc)) from exc


def _root(a) -> Path:
    return resolve_path(a.root) or Path.cwd().resolve()


def _logs(a, root: Path) -> Path:
    if a.logs:
        return resolve_path(a.logs, base=root) or root / ".run-apps"
    configured = load_settings().run_apps_log_dir
    if configured is None:
        return root / ".run-apps"
    if configured.is_absolute():
        return configured
    return (root / configured).resolve()


def _apps(a, root: Path, pattern) -> list:
    try:
        return discover(
            root,
            pattern,
            require_pom=True,
            require_main=True,
        )
    except FileNotFoundError as exc:
        raise SystemExit(str(exc)) from exc


def _stop_matching(pattern, root: Path, logs: Path, *, force_stop: bool) -> int:
    state = StateStore()
    known = state.load()
    targets: dict[str, AppProcess] = {}
    processes = java_processes()

    for key, app in list(known.items()):
        if not is_alive(app.pid):
            known.pop(key)
            continue
        if pattern.search(app.project):
            targets[key] = app

    for repo in _apps_query(root, pattern):
        key = repo.key
        if key in targets:
            continue
        pids = find_running(repo.path, processes=processes)
        if pids:
            targets[key] = AppProcess(
                project=repo.name,
                path=key,
                pid=pids[0],
                log=str(logs / f"{repo.name}.log"),
                started_at=0.0,
            )

    if not targets:
        print("⚠️  No hay apps corriendo que coincidan con el patrón.")
        state.save(known)
        return 0

    report = Report("Stop")
    for key, app in targets.items():
        if stop_app(app, force=force_stop):
            known.pop(key, None)
            report.add(Result(app.project, Status.OK, "detenida"))
        else:
            report.add(Result(app.project, Status.FAIL, "no se pudo detener"))

    state.save(known)
    report.print_summary()
    return report.exit_code()


def _apps_query(root: Path, pattern) -> list:
    if not root.is_dir():
        return []
    try:
        return discover(root, pattern, require_pom=True)
    except FileNotFoundError:
        return []


# ---------------------------------------------------------------- comandos

def _describe(opts: LaunchOptions) -> str:
    parts = []
    if opts.debug:
        parts.append(f"debug {opts.debug_port}")
    if opts.devtools:
        parts.append("devtools")
    if opts.fast:
        parts.append("fast")
    if opts.profile:
        parts.append(f"perfil {opts.profile}")
    return ", ".join(parts) or "sin flags"


@command(
    "mrun",
    "levanta en local las apps Spring Boot que matcheen un patrón",
    args=[mrun_args],
)
def mrun(a) -> int:
    settings = load_settings()
    root = _root(a)
    pattern = _pattern(a, default=".*")
    logs = _logs(a, root)

    apps = _apps(a, root, pattern)
    if not apps:
        print(f"⚠️  No hay apps Spring Boot que coincidan con '{pattern.pattern}' en {root}")
        return 0

    if not a.dry_run:
        try:
            maven.validate_java(settings)
            maven.find_mvn()
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from exc

    env = maven.build_env(settings, spring_profile=a.profile)
    state = StateStore()
    known = state.load()
    processes = java_processes()

    for key, app in list(known.items()):
        if not is_alive(app.pid):
            known.pop(key)

    launches = state.load_launches()
    current = LaunchOptions(debug=a.debug, debug_port=a.debug_port, devtools=a.devtools,
                            fast=a.fast, profile=a.profile)

    report = Report("Apps")
    started: list[AppProcess] = []
    debug_targets: list[tuple[str, int]] = []
    used_debug_ports = {
        app.debug_port for app in known.values() if app.debug_port is not None
    }
    launched_at = time.monotonic()

    print("=" * 58)
    print(f"🚀 Apps encontradas ({len(apps)})")
    print(f"☕ Java: {settings.java_home or '[JAVA_HOME del proceso]'}")
    print(f"🌱 Perfil: {a.profile or settings.spring_profile}")
    print(f"📝 Logs: {logs}")
    if a.reload:
        print("Reload: cada app se relanza con la config de su ultimo mrun")
    else:
        if a.debug:
            print(f"🐞 Debug JDWP: desde el puerto {a.debug_port}")
        if a.devtools:
            print("Devtools: reinicio automatico al compilar (mcompile)")
        if a.fast:
            print(f"Maven rapido: {' '.join(hotreload.FAST_FLAGS)}")
    print("=" * 58)

    for repo in apps:
        key = repo.key
        known_app = known.get(key)
        pids = find_running(repo.path, processes=processes)
        if known_app is not None and is_alive(known_app.pid) and known_app.pid not in pids:
            pids.append(known_app.pid)

        opts = current
        if a.reload:
            if key not in launches:
                report.add(Result(repo.name, Status.SKIP,
                                  "sin lanzamiento previo; usa mrun con flags"))
                print(f"  -- {repo.name}: sin lanzamiento previo, se omite.")
                continue
            opts = launches[key]
            print(f"  {repo.name}: {_describe(opts)}")
            if pids and not a.dry_run:
                running = known_app or AppProcess(
                    project=repo.name, path=key, pid=pids[0],
                    log=str(logs / f"{repo.name}.log"), started_at=0.0,
                )
                if not stop_app(running, force=a.force):
                    report.add(Result(repo.name, Status.FAIL, "no se pudo detener"))
                    continue
                known.pop(key, None)
                if running.debug_port is not None:
                    used_debug_ports.discard(running.debug_port)
                state.save(known)
                pids = []
            elif pids:
                pids = []  # dry-run: se reiniciaria

        if pids:
            detail = f"ya corriendo (pid {pids[0]})"
            if opts.debug:
                if known_app is not None and known_app.debug_port:
                    detail += f" · debug {known_app.debug_port}"
                    debug_targets.append((repo.name, known_app.debug_port))
                else:
                    detail += " · sin debug; usá mstop y relanzá"
            report.add(Result(repo.name, Status.SKIP, detail))
            print(f"  ↪ {repo.name} ya está corriendo, se omite.")
            if known_app is None:
                known[key] = AppProcess(
                    project=repo.name,
                    path=key,
                    pid=pids[0],
                    log=str(logs / f"{repo.name}.log"),
                    started_at=time.time(),
                )
            continue

        log = logs / f"{repo.name}.log"
        if a.dry_run:
            detail = f"levantaría (log {log})"
            if opts.debug:
                detail += f" · debug desde {opts.debug_port}"
            report.add(Result(repo.name, Status.DRY, detail))
            print(f"  ℹ {repo.name} se levantaría (log: {log})")
            continue

        extra_args: list[str] = list(hotreload.FAST_FLAGS) if opts.fast else []
        app_env = env
        if opts.profile != a.profile:
            app_env = maven.build_env(settings, spring_profile=opts.profile)
        if opts.devtools:
            try:
                jar = hotreload.ensure_devtools_jar(repo.path, env=env)
            except RuntimeError as exc:
                report.add(Result(repo.name, Status.FAIL, str(exc)))
                print(f"  ERROR {repo.name}: {exc}", file=sys.stderr)
                continue
            extra_args += hotreload.devtools_args(jar, hotreload.ensure_devtools_classpath())
            app_env = {**app_env,
                       **hotreload.devtools_env(hotreload.spring_boot_version(repo.path))}

        debug_port = None
        if opts.debug:
            try:
                debug_port = free_debug_port(opts.debug_port or 5005, used_debug_ports)
            except RuntimeError as exc:
                report.add(Result(repo.name, Status.FAIL, str(exc)))
                print(f"  ❌ {repo.name}: {exc}", file=sys.stderr)
                continue
            used_debug_ports.add(debug_port)

        try:
            app = start_app(
                repo,
                log=log,
                env=app_env,
                extra_args=extra_args,
                debug_port=debug_port,
            )
        except RuntimeError as exc:
            report.add(Result(repo.name, Status.FAIL, str(exc)))
            print(f"  ❌ {repo.name}: {exc}", file=sys.stderr)
            continue

        known[key] = app
        started.append(app)
        launches[key] = LaunchOptions(debug=opts.debug, debug_port=debug_port,
                                      devtools=opts.devtools, fast=opts.fast,
                                      profile=opts.profile)
        if debug_port is not None:
            debug_targets.append((repo.name, debug_port))
            print(f"  ▶ {repo.name} (pid {app.pid}, debug {debug_port}, log: {log})")
        else:
            print(f"  ▶ {repo.name} (pid {app.pid}, log: {log})")

    state.save(known)
    if started:
        state.save_launches(launches)

    if started:
        print()
        print(f"⏳ Esperando arranque (timeout {a.timeout}s)...")
        results = wait_ready(started, timeout=a.timeout)
        for app in started:
            result = results.get(app.path)
            if result is None:
                continue
            app.port = result.port
            detail = result.detail or app.log
            if result.elapsed is not None:
                detail = f"{detail} · {format_elapsed(result.elapsed)}"
            report.add(Result(app.project, result.status, detail))
        state.save(known)

        total = time.monotonic() - launched_at
        print()
        print(f"⏱️  Tiempo total: {format_elapsed(total)}")
        print(f"Para detener: mstop '{pattern.pattern}'")

    if debug_targets:
        print()
        print("🐞 Debug en IntelliJ (Run > Edit Configurations > Remote JVM Debug):")
        for name, port in debug_targets:
            print(f"  {name}: localhost:{port}")

    report.print_summary()
    return report.exit_code()


@command(
    "mstop",
    "detiene las apps Spring Boot que matcheen un patrón",
    args=[mstop_args],
)
def mstop(a) -> int:
    root = _root(a)
    pattern = _pattern(a, default=".*")
    logs = _logs(a, root)
    return _stop_matching(pattern, root, logs, force_stop=a.force)


@command(
    "mstatus",
    "muestra las apps levantadas por ddt",
    args=[mstatus_args],
)
def mstatus(a) -> int:
    pattern = _pattern(a, default=None) if (a.pattern or a.repos) else None
    state = StateStore()
    known = state.load()

    rows: list[AppProcess] = []
    stale: list[str] = []
    for key, app in known.items():
        if not is_alive(app.pid):
            stale.append(key)
            continue
        if pattern is not None and not pattern.search(app.project):
            continue
        rows.append(app)

    for key in stale:
        known.pop(key, None)
    if stale:
        state.save(known)

    if not rows:
        print("ℹ  No hay apps corriendo levantadas por ddt.")
        return 0

    print("=" * 58)
    print("📊 Apps corriendo")
    print("=" * 58)
    for app in rows:
        port = f" puerto {app.port}" if app.port else ""
        debug = f" debug {app.debug_port}" if app.debug_port else ""
        print(f"  {app.project:<30} pid {app.pid}{port}{debug}")
        print(f"    log: {app.log}")
    print("=" * 58)
    return 0
