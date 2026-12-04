import os
import sys
import time
from pathlib import Path

from daily_dev_tools.core import apps
from daily_dev_tools.core.apps import (
    AppProcess,
    StateStore,
    find_running,
    format_elapsed,
    free_debug_port,
    is_alive,
    jdwp_argument,
    port_from_log,
    read_log,
    spring_boot_args,
    start_app,
    stop_app,
    wait_ready,
)
from daily_dev_tools.core.report import Status
from daily_dev_tools.core.repos import Repo, project_key


def test_state_store_ida_y_vuelta(tmp_path):
    store = StateStore(tmp_path / "state.json")
    app = AppProcess(
        project="api",
        path="C:/ws/api",
        pid=123,
        log="C:/ws/.run-apps/api.log",
        started_at=1.0,
        port=8080,
        debug_port=5005,
    )

    store.save({app.path: app})
    loaded = store.load()

    assert loaded[app.path] == app

    store.remove(app.path)
    assert store.load() == {}


def test_state_store_tolera_json_roto(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{roto", encoding="utf-8")
    assert StateStore(path).load() == {}


def test_port_from_log():
    text = "Tomcat started on port 8081 (http) with context path ''"
    assert port_from_log(text) == 8081
    assert port_from_log("nada") is None


def test_format_elapsed():
    assert format_elapsed(4.24) == "4.2s"
    assert format_elapsed(65) == "1m 05s"
    assert format_elapsed(3725) == "1h 02m 05s"


def test_jdwp_argument():
    arg = jdwp_argument(5005)
    assert "transport=dt_socket" in arg
    assert "suspend=n" in arg
    assert "address=*:5005" in arg


def test_free_debug_port_evita_reservados():
    assert free_debug_port(5005, {5005}) != 5005


def test_spring_boot_args_agrega_debug():
    args = spring_boot_args(["-q"], debug_port=5005)
    assert args[0] == "-q"
    assert args[1].startswith("-Dspring-boot.run.jvmArguments=")
    assert "address=*:5005" in args[1]


def test_read_log_tail(tmp_path):
    log = tmp_path / "app.log"
    log.write_text("x" * 100 + "final", encoding="utf-8")
    assert read_log(log, limit=10).endswith("final")


def test_find_running_filtra_por_proyecto(tmp_path):
    api = tmp_path / "api"
    api_extra = tmp_path / "api-extra"
    otro = tmp_path / "otro"
    processes = [
        (1, f"java -Dmaven.multiModuleProjectDirectory={project_key(api)} -jar x"),
        (2, f"java -Dmaven.multiModuleProjectDirectory={project_key(api_extra)} -jar y"),
        (3, f"java -Dmaven.multiModuleProjectDirectory={project_key(otro)} -jar z"),
    ]

    assert find_running(api, processes=processes) == [1]


def test_is_alive_propio_proceso():
    assert is_alive(os.getpid()) is True
    assert is_alive(999_999_999) is False


def test_wait_ready_detecta_arranque(tmp_path):
    log = tmp_path / "app.log"
    log.write_text(
        "Tomcat started on port 8080\nStarted App in 2.5 seconds\n",
        encoding="utf-8",
    )
    app = AppProcess(
        project="app",
        path="C:/ws/app",
        pid=os.getpid(),
        log=str(log),
        started_at=time.time(),
    )

    result = wait_ready([app], timeout=1, poll_interval=0.01)[app.path]

    assert result.status is Status.OK
    assert result.port == 8080
    assert result.elapsed is not None
    assert result.elapsed >= 0


def test_wait_ready_detecta_fallo(tmp_path):
    log = tmp_path / "app.log"
    log.write_text("APPLICATION FAILED TO START\n", encoding="utf-8")
    app = AppProcess(
        project="app",
        path="C:/ws/app",
        pid=os.getpid(),
        log=str(log),
        started_at=time.time(),
    )

    result = wait_ready([app], timeout=1, poll_interval=0.01)[app.path]

    assert result.status is Status.FAIL


def test_wait_ready_timeout(tmp_path):
    log = tmp_path / "app.log"
    log.write_text("compilando...\n", encoding="utf-8")
    app = AppProcess(
        project="app",
        path="C:/ws/app",
        pid=os.getpid(),
        log=str(log),
        started_at=time.time(),
    )

    result = wait_ready([app], timeout=0, poll_interval=0.01)[app.path]

    assert result.status is Status.TIMEOUT


def test_wait_ready_timeout_es_por_app(tmp_path):
    logs = []
    for name in ("old", "new"):
        log = tmp_path / f"{name}.log"
        log.write_text("compilando...\n", encoding="utf-8")
        logs.append(log)

    now = time.time()
    old = AppProcess(
        project="old",
        path="C:/ws/old",
        pid=os.getpid(),
        log=str(logs[0]),
        started_at=now - 10,
    )
    new = AppProcess(
        project="new",
        path="C:/ws/new",
        pid=os.getpid(),
        log=str(logs[1]),
        started_at=now,
    )

    began = time.monotonic()
    results = wait_ready([old, new], timeout=0.2, poll_interval=0.02)
    waited = time.monotonic() - began

    assert results[old.path].status is Status.TIMEOUT
    assert results[new.path].status is Status.TIMEOUT
    assert waited >= 0.18


def test_wait_ready_revisa_al_vencer(tmp_path):
    """Una app que arrancó en el último intervalo no debe quedar en timeout."""
    log = tmp_path / "app.log"
    log.write_text(
        "Tomcat started on port 8080\nStarted App in 2.5 seconds\n",
        encoding="utf-8",
    )
    app = AppProcess(
        project="app",
        path="C:/ws/app",
        pid=os.getpid(),
        log=str(log),
        started_at=time.time(),
    )

    result = wait_ready([app], timeout=0, poll_interval=0.01)[app.path]

    assert result.status is Status.OK
    assert result.port == 8080


def test_start_wait_stop_proceso_real(tmp_path, monkeypatch):
    script = tmp_path / "fake_app.py"
    script.write_text(
        "import time\n"
        "print('Tomcat started on port 8080', flush=True)\n"
        "print('Started Demo in 1.0 seconds', flush=True)\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    project = tmp_path / "api"
    project.mkdir()
    repo = Repo(path=project, name="api")
    log = tmp_path / "api.log"

    monkeypatch.setattr(apps, "find_mvn", lambda: sys.executable)

    app = start_app(repo, log=log, env=os.environ.copy(), extra_args=[str(script)])
    try:
        result = wait_ready([app], timeout=10, poll_interval=0.1)[app.path]
        assert result.status is Status.OK
        assert result.port == 8080
    finally:
        assert stop_app(app, force=True) is True

    assert is_alive(app.pid) is False


# ------------------------------------------------------------ launches (--reload)

def test_launches_survive_save_of_apps(tmp_path):
    from daily_dev_tools.core.apps import AppProcess, LaunchOptions, StateStore

    store = StateStore(tmp_path / "state.json")
    store.save_launches({"k": LaunchOptions(debug=True, debug_port=5007, devtools=True,
                                            fast=True, profile="dev")})
    store.save({"k": AppProcess(project="p", path="k", pid=1, log="l", started_at=0.0)})
    store.save({})  # como mstop: la app sale del estado
    launches = store.load_launches()
    assert launches["k"] == LaunchOptions(debug=True, debug_port=5007, devtools=True,
                                          fast=True, profile="dev")
    assert store.load() == {}


def test_load_launches_tolerates_missing_or_bad_data(tmp_path):
    from daily_dev_tools.core.apps import StateStore

    store = StateStore(tmp_path / "state.json")
    assert store.load_launches() == {}
    (tmp_path / "state.json").write_text('{"launches": {"k": {"nope": 1}}}', encoding="utf-8")
    assert store.load_launches() == {}


def test_describe_launch_options():
    from daily_dev_tools.commands.services import _describe
    from daily_dev_tools.core.apps import LaunchOptions

    assert _describe(LaunchOptions()) == "sin flags"
    assert _describe(LaunchOptions(debug=True, debug_port=5007, devtools=True, fast=True)) == (
        "debug 5007, devtools, fast")