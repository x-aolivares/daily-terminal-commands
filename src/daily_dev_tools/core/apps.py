"""Ciclo de vida de apps Spring Boot levantadas con `mvn spring-boot:run`."""
from __future__ import annotations

import csv
import json
import os
import re
import signal
import socket
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Mapping, Sequence

from ..config import CONFIG_DIR
from .maven import find_mvn
from .report import Status
from .repos import Repo, project_key

STATE_FILE = CONFIG_DIR / "run-apps.json"

STARTED_RE = re.compile(r"Started .* in [0-9.]+ seconds")
FAILED_RE = re.compile(r"APPLICATION FAILED|BUILD FAILURE|Application run failed")
PORT_RE = re.compile(r"(?:Tomcat|Netty|Jetty) started on port (\d+)")


@dataclass
class AppProcess:
    project: str
    path: str
    pid: int
    log: str
    started_at: float
    port: int | None = None
    debug_port: int | None = None


@dataclass
class LaunchOptions:
    """Opciones con que se lanzo una app; `mrun --reload` las reutiliza."""
    debug: bool = False
    debug_port: int | None = None
    devtools: bool = False
    fast: bool = False
    profile: str | None = None


@dataclass(frozen=True)
class WaitResult:
    status: Status
    port: int | None = None
    detail: str = ""
    elapsed: float | None = None


def format_elapsed(seconds: float) -> str:
    """Formato corto y legible para tiempos de arranque."""
    total = max(0, int(round(seconds)))
    if total < 60:
        return f"{seconds:.1f}s"

    minutes, remainder = divmod(total, 60)
    if minutes < 60:
        return f"{minutes}m {remainder:02d}s"

    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m {remainder:02d}s"


def jdwp_argument(port: int) -> str:
    """Argumento JVM para que IntelliJ se adjunte por socket."""
    return (
        "-agentlib:jdwp=transport=dt_socket,server=y,"
        f"suspend=n,address=*:{port}"
    )


def free_debug_port(start: int, reserved: set[int] | None = None) -> int:
    """Busca un puerto libre para JDWP, evitando los ya reservados."""
    taken = reserved if reserved is not None else set()
    first = max(1, start)
    for port in range(first, min(65_535, first + 999) + 1):
        if port in taken:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    raise RuntimeError(f"no hay puertos JDWP libres desde {start}")


def spring_boot_args(
    extra_args: Sequence[str] = (),
    *,
    debug_port: int | None = None,
) -> list[str]:
    args = list(extra_args)
    if debug_port is not None:
        args.append(f"-Dspring-boot.run.jvmArguments={jdwp_argument(debug_port)}")
    return args


class StateStore:
    """Estado global de apps levantadas por ddt.

    Es global a propósito: permite correr `mstop` desde cualquier carpeta.
    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or STATE_FILE

    def load(self) -> dict[str, AppProcess]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

        apps: dict[str, AppProcess] = {}
        for key, item in (raw.get("apps") or {}).items():
            try:
                apps[key] = AppProcess(**item)
            except (TypeError, ValueError):
                continue
        return apps

    def _raw(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def load_launches(self) -> dict[str, LaunchOptions]:
        """Ultimas opciones de lanzamiento por app (sobreviven a `mstop`)."""
        launches: dict[str, LaunchOptions] = {}
        for key, item in (self._raw().get("launches") or {}).items():
            try:
                launches[key] = LaunchOptions(**item)
            except (TypeError, ValueError):
                continue
        return launches

    def save_launches(self, launches: Mapping[str, LaunchOptions]) -> None:
        raw = self._raw()
        raw["launches"] = {key: asdict(opts) for key, opts in launches.items()}
        self._write(raw)

    def _write(self, payload: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def save(self, apps: Mapping[str, AppProcess]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"apps": {key: asdict(app) for key, app in apps.items()}}
        launches = self._raw().get("launches")
        if launches:
            payload["launches"] = launches
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def remove(self, key: str) -> None:
        apps = self.load()
        apps.pop(key, None)
        self.save(apps)


# --------------------------------------------------------------- procesos OS

def _powershell_json(script: str):
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        return json.loads(result.stdout)
    except ValueError:
        return None


def _windows_java_processes() -> list[tuple[int, str]]:
    data = _powershell_json(
        "Get-CimInstance Win32_Process -Filter \"Name='java.exe'\" | "
        "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"
    )
    if data is None:
        return []
    items = data if isinstance(data, list) else [data]
    processes: list[tuple[int, str]] = []
    for item in items:
        try:
            processes.append((int(item["ProcessId"]), item.get("CommandLine") or ""))
        except (KeyError, TypeError, ValueError):
            continue
    return processes


def _posix_java_processes() -> list[tuple[int, str]]:
    try:
        result = subprocess.run(
            ["ps", "-eo", "pid=,args="],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    processes: list[tuple[int, str]] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        pid, _, args = line.partition(" ")
        if "java" not in args:
            continue
        try:
            processes.append((int(pid), args))
        except ValueError:
            continue
    return processes


def java_processes() -> list[tuple[int, str]]:
    return _windows_java_processes() if os.name == "nt" else _posix_java_processes()


def _command_matches_project(command: str, needle: str) -> bool:
    """Evita que `C:/ws/api` matchee `C:/ws/api-extra`."""
    start = 0
    while True:
        index = command.find(needle, start)
        if index == -1:
            return False
        after = command[index + len(needle): index + len(needle) + 1]
        if after in ("", " ", '"', "'"):
            return True
        start = index + 1


def find_running(
    project: Path | str,
    *,
    processes: Sequence[tuple[int, str]] | None = None,
) -> list[int]:
    """PIDs java cuyo `multiModuleProjectDirectory` apunta al proyecto."""
    needle = project_key(project).lower()
    found: list[int] = []
    for pid, command in processes if processes is not None else java_processes():
        normalized = command.replace("\\", "/").lower()
        if (
            "multimoduleprojectdirectory=" in normalized
            and _command_matches_project(normalized, needle)
        ):
            found.append(pid)
    return found


def is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            result = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        for row in csv.reader(result.stdout.splitlines()):
            if len(row) > 1 and row[1].strip() == str(pid):
                return True
        return False

    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


# ------------------------------------------------------------------ arranque

def start_app(
    repo: Repo,
    *,
    log: Path,
    env: Mapping[str, str],
    extra_args: Sequence[str] = (),
    debug_port: int | None = None,
) -> AppProcess:
    mvn = find_mvn()
    command = [
        mvn,
        "-B",
        *spring_boot_args(extra_args, debug_port=debug_port),
        "spring-boot:run",
    ]
    log.parent.mkdir(parents=True, exist_ok=True)

    kwargs: dict = {
        "cwd": str(repo.path),
        "env": dict(env),
        "stdin": subprocess.DEVNULL,
        "stdout": None,
        "stderr": subprocess.STDOUT,
    }

    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0)
        kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True

    try:
        with log.open("wb") as output:
            kwargs["stdout"] = output
            process = subprocess.Popen(command, **kwargs)
    except OSError as exc:
        raise RuntimeError(f"no se pudo lanzar Maven en {repo.path}: {exc}") from exc

    return AppProcess(
        project=repo.name,
        path=repo.key,
        pid=process.pid,
        log=str(log),
        started_at=time.time(),
        debug_port=debug_port,
    )


def read_log(path: Path | str, limit: int = 200_000) -> str:
    try:
        with Path(path).open("rb") as file:
            file.seek(0, os.SEEK_END)
            size = file.tell()
            file.seek(max(0, size - limit))
            return file.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def port_from_log(text: str) -> int | None:
    matches = PORT_RE.findall(text)
    return int(matches[-1]) if matches else None


def wait_ready(
    apps: Sequence[AppProcess],
    *,
    timeout: int,
    poll_interval: float = 3.0,
) -> dict[str, WaitResult]:
    """Espera arranque/fallo hasta `timeout`; devuelve resultados por path."""
    pending = list(apps)
    results: dict[str, WaitResult] = {}
    wall_started = time.time()
    limit = max(0, timeout)

    def started_at(app: AppProcess) -> float:
        return app.started_at or wall_started

    def elapsed_for(app: AppProcess) -> float:
        return max(0.0, time.time() - started_at(app))

    def check(app: AppProcess) -> WaitResult | None:
        log = read_log(app.log)
        elapsed = elapsed_for(app)
        if STARTED_RE.search(log):
            port = port_from_log(log)
            detail = f"puerto {port}" if port else "arrancada"
            return WaitResult(Status.OK, port, detail, elapsed)
        if FAILED_RE.search(log):
            return WaitResult(Status.FAIL, detail="falló al arrancar", elapsed=elapsed)
        if not is_alive(app.pid):
            return WaitResult(Status.FAIL, detail="el proceso terminó", elapsed=elapsed)
        return None

    def scan() -> None:
        for app in list(pending):
            result = check(app)
            if result is not None:
                results[app.path] = result
                pending.remove(app)

    # El timeout es por app, desde que cada una se lanzó. Así una app que
    # arrancó más tarde no hereda el tiempo ya consumido por las anteriores.
    while pending:
        scan()
        if not pending:
            break

        now = time.time()
        expired = [
            app for app in pending if now >= started_at(app) + limit
        ]
        if expired:
            for app in expired:
                results[app.path] = WaitResult(
                    Status.TIMEOUT,
                    detail=f"timeout {timeout}s",
                    elapsed=elapsed_for(app),
                )
                pending.remove(app)
            continue

        deadline = min(started_at(app) + limit for app in pending)
        time.sleep(min(poll_interval, max(0.0, deadline - now)))

    return results


# --------------------------------------------------------------------- parar

def stop_app(app: AppProcess, *, force: bool = False) -> bool:
    pids: set[int] = set()
    if is_alive(app.pid):
        pids.add(app.pid)
    pids.update(find_running(app.path))

    if not pids:
        return True

    ok = True
    for pid in sorted(pids):
        if os.name == "nt":
            result = subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
            )
            if result.returncode not in (0, 128):
                ok = False
            continue

        try:
            group = os.getpgid(pid)
            os.killpg(group, signal.SIGKILL if force else signal.SIGTERM)
            if not force:
                for _ in range(15):
                    if not is_alive(pid):
                        break
                    time.sleep(0.2)
                if is_alive(pid):
                    os.killpg(group, signal.SIGKILL)
        except ProcessLookupError:
            continue
        except OSError:
            try:
                os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
            except OSError:
                ok = False
    return ok
