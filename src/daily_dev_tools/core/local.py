"""Ajustes locales de prueba para los servicios yappy-trnxd-*.

Cada paso es una funcion pura (texto -> texto + lista de cambios), idempotente
y de alcance acotado: solo toca las claves que le corresponden. El plan de un
repo junta los cambios de todos los pasos por archivo y recien al final se
escribe. Nada se commitea: `revert` restaura el contenido original guardado.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

STEPS = ("profile", "parent", "port", "db", "password", "aws", "hosts", "ide")

APP_PROPS = Path("src/main/resources/application.properties")
DEV_PROPS = Path("src/main/resources/application-dev.properties")
PARAMS_JSON = Path(".circleci/parameters.json")
JAVA_SRC = Path("src/main/java")
IDE_DIR = Path(".idea/runConfigurations")
IDE_MODULES = Path(".idea/modules.xml")
DEFAULT_DEBUG_PORT = 5005

LOCAL_DB_PORT = "3306"
LOCAL_DB_USER = "root"
LOCAL_DB_PASSWORD = "root"
LOCAL_HOST = "https://localhost"

# Puerto literal -> clave de Parameter Store del servicio real. Se usa cuando el
# application.properties base no trae el placeholder `${/config/.../port}`.
DEFAULT_PORT_KEYS: dict[str, str] = {
    "8401": "/config/backend/personal-profile/application/port",
    "8402": "/config/backend/commerce-profile/application/port",
    "8404": "/config/backend/payment-method/application/port",
    "8302": "/config/backend/personal-oauth-token/application/port",
    "8308": "/config/backend/business-oauth-token/application/port",
    "8424": "/config/backend/collection-method/application/port",
    "8443": "/config/backend/qr/application/port",
    "8540": "/config/backend/transaction-limit/application/port",
}

# Claves que son identificadores del propio servicio, no hosts de otro servicio.
_EXCLUDED_KEY = re.compile(r"(\.source$|cloud-event|\.port$)")
_HOST_ONLY = re.compile(r"^https?://[^/\s$]+$")
_VAR_PORT = re.compile(r"^\$\{(?P<var>[A-Za-z][\w.\-]*)\}(?::(?P<port>\$\{/[^}]+\}|\d+))?$")
_PS_PORT = re.compile(r"^\$\{/config/[^}]+/port\}$")
_LINE = re.compile(
    r"^(?P<key>[^#=\s!][^=\s]*)(?P<sep>[ \t]*=[ \t]*)(?P<val>[^\r\n]*)(?P<eol>\r?\n|$)"
)
_JDBC_LOCAL = re.compile(r"(jdbc:(?:aws-wrapper:)?mysql://localhost:)\d+(?=/)")
_PARENT = re.compile(r"<parent>.*?</parent>", re.DOTALL)
_VERSION_TAG = re.compile(r"(<version>)([^<]*)(</version>)")


@dataclass(frozen=True)
class Change:
    step: str
    key: str
    old: str
    new: str


@dataclass
class FileEdit:
    path: Path
    original: str
    text: str
    changes: list[Change] = field(default_factory=list)
    existed: bool = True  # False: el archivo no existia y lo crea mlocal

    @property
    def changed(self) -> bool:
        return self.text != self.original


# --------------------------------------------------------------- utilidades

def read_text(path: Path) -> str:
    # newline="" conserva CRLF/LF original.
    with path.open("r", encoding="utf-8", newline="") as file:
        return file.read()


def write_text(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        file.write(text)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_props(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        match = _LINE.match(line)
        if match:
            values[match["key"]] = match["val"]
    return values


def map_props(text: str, step: str, fn) -> tuple[str, list[Change]]:
    """Aplica fn(key, value) -> nuevo valor | None a cada propiedad activa."""
    out: list[str] = []
    changes: list[Change] = []
    for line in text.splitlines(keepends=True):
        match = _LINE.match(line)
        if match:
            new = fn(match["key"], match["val"])
            if new is not None and new != match["val"]:
                changes.append(Change(step, match["key"], match["val"], new))
                line = f'{match["key"]}{match["sep"]}{new}{match["eol"]}'
        out.append(line)
    return "".join(out), changes


def parse_port_keys(raw: str) -> dict[str, str]:
    """`8402=/config/.../port;8404=/config/.../port` -> dict."""
    result: dict[str, str] = {}
    for item in re.split(r"[;,\s]+", raw.strip()):
        if "=" in item:
            port, key = item.split("=", 1)
            if port.strip().isdigit() and key.strip().startswith("/"):
                result[port.strip()] = key.strip()
    return result


# -------------------------------------------------------------------- pasos

def step_profile(app: str, profile: str) -> tuple[str, list[Change], bool]:
    """Activa `spring.profiles.active` en application.properties."""
    found = False

    def fn(key: str, _value: str) -> str | None:
        nonlocal found
        if key == "spring.profiles.active":
            found = True
            return profile
        return None

    text, changes = map_props(app, "profile", fn)
    if found:
        return text, changes, True

    commented = re.compile(r"(?m)^#[ \t]*spring\.profiles\.active[ \t]*=[^\r\n]*")
    match = commented.search(text)
    if not match:
        return text, changes, False
    new_line = f"spring.profiles.active={profile}"
    changes.append(Change("profile", "spring.profiles.active", match.group(0), new_line))
    return text[: match.start()] + new_line + text[match.end():], changes, True


def step_parent(pom: str, version: str) -> tuple[str, list[Change]]:
    """Pone el `<parent>` interno en la version `version` (no toca spring-boot)."""
    match = _PARENT.search(pom)
    if not match:
        return pom, []
    block = match.group(0)
    if "spring-boot" in block or "org.springframework" in block:
        return pom, []

    changes: list[Change] = []

    def replace(m: re.Match[str]) -> str:
        if m.group(2) != version:
            changes.append(Change("parent", "parent.version", m.group(2), version))
        return f"{m.group(1)}{version}{m.group(3)}"

    new_block = _VERSION_TAG.sub(replace, block, count=1)
    return pom[: match.start()] + new_block + pom[match.end():], changes


def read_service_port(params: Path) -> str | None:
    """Valor de `service_port` en .circleci/parameters.json (busca en anidados)."""
    try:
        data = json.loads(read_text(params))
    except (OSError, ValueError):
        return None

    def find(node) -> str | None:
        if isinstance(node, dict):
            value = node.get("service_port")
            if isinstance(value, str) and value:
                return value
            for child in node.values():
                if (found := find(child)) is not None:
                    return found
        elif isinstance(node, list):
            for child in node:
                if (found := find(child)) is not None:
                    return found
        return None

    return find(data)


def step_port(dev: str, port_key: str) -> tuple[str, list[Change]]:
    placeholder = "${" + port_key + "}"
    return map_props(dev, "port", lambda k, _v: placeholder if k == "server.port" else None)


def step_db(dev: str) -> tuple[str, list[Change]]:
    """URLs jdbc locales al 3306 y credenciales root/root en texto plano."""
    if not re.search(r"jdbc:(?:aws-wrapper:)?mysql://localhost", dev):
        return dev, []

    def fn(key: str, value: str) -> str | None:
        if key == "datasource.username":
            return LOCAL_DB_USER
        if key == "datasource.password":
            return LOCAL_DB_PASSWORD
        if "jdbc:" in value:
            return _JDBC_LOCAL.sub(lambda m: f"{m.group(1)}{LOCAL_DB_PORT}", value)
        return None

    return map_props(dev, "db", fn)


def step_aws(dev: str, region: str) -> tuple[str, list[Change]]:
    def fn(key: str, _value: str) -> str | None:
        if key == "aws.region":
            return region
        if key == "aws.parameter-store.enable":
            return "true"
        return None

    return map_props(dev, "aws", fn)


def _resolve_ported(main_value: str, port_keys: dict[str, str]) -> tuple[str | None, str | None]:
    """Valor `${var}:${/config/.../port}` a partir del valor del archivo base.

    Devuelve (valor, advertencia). El valor es None si el base no tiene forma
    de servicio con puerto o si el puerto literal no esta en el mapa.
    """
    match = _VAR_PORT.match(main_value)
    if not match or not match["port"]:
        return None, None
    port = match["port"]
    if _PS_PORT.match(port):
        return main_value, None
    if port in port_keys:
        return "${" + match["var"] + "}:${" + port_keys[port] + "}", None
    return None, f"puerto literal {port} sin clave de Parameter Store (LOCAL_PORT_KEYS)"


def step_hosts(
    dev: str, main: dict[str, str], port_keys: dict[str, str]
) -> tuple[str, list[Change], list[str]]:
    """Hosts de servicios externos: https://localhost + puerto del servicio real."""
    warnings: list[str] = []

    def fn(key: str, value: str) -> str | None:
        if _EXCLUDED_KEY.search(key):
            return None
        host_only = bool(_HOST_ONLY.match(value))
        var_port = _VAR_PORT.match(value)
        if not host_only and not var_port:
            return None

        resolved, warning = _resolve_ported(main.get(key, ""), port_keys)
        if resolved is not None:
            return resolved
        if warning:
            warnings.append(f"{key}: {warning}")

        if host_only:
            return LOCAL_HOST
        # `${var}` o `${var}:puerto` en dev, sin puerto derivable del base.
        port = var_port["port"]
        if port and port in port_keys:
            return "${" + var_port["var"] + "}:${" + port_keys[port] + "}"
        if port and not _PS_PORT.match(port):
            warnings.append(f"{key}: puerto literal {port} sin clave de Parameter Store")
        return None

    text, changes = map_props(dev, "hosts", fn)
    return text, changes, warnings


def step_password_java(text: str) -> tuple[str, list[Change]]:
    """`setPassword(getSecretPassword())` -> `setPassword(dataSourcePassword)`."""
    old, new = "setPassword(getSecretPassword())", "setPassword(dataSourcePassword)"
    if old not in text or "dataSourcePassword" not in text:
        return text, []
    count = text.count(old)
    return text.replace(old, new), [Change("password", f"{new} x{count}", old, new)]


# --------------------------------------------------------------------- plan

def plan_repo(
    repo: Path,
    steps: tuple[str, ...],
    *,
    profile: str,
    region: str,
    version: str,
    port_keys: dict[str, str],
) -> tuple[list[FileEdit], list[str]]:
    """Calcula las ediciones de un repo sin escribir nada."""
    edits: dict[Path, FileEdit] = {}
    warnings: list[str] = []

    def load(rel: Path) -> FileEdit | None:
        path = repo / rel
        if path in edits:
            return edits[path]
        if not path.is_file():
            return None
        text = read_text(path)
        edits[path] = FileEdit(path, text, text)
        return edits[path]

    def apply(edit: FileEdit, text: str, changes: list[Change]) -> None:
        edit.text = text
        edit.changes.extend(changes)

    if "profile" in steps:
        app = load(APP_PROPS)
        if app is None:
            warnings.append(f"profile: falta {APP_PROPS}")
        else:
            text, changes, found = step_profile(app.text, profile)
            apply(app, text, changes)
            if not found:
                warnings.append("profile: no hay spring.profiles.active en application.properties")

    if "parent" in steps:
        pom = load(Path("pom.xml"))
        if pom is not None:
            apply(pom, *step_parent(pom.text, version))

    dev = load(DEV_PROPS)
    dev_steps = [s for s in ("port", "db", "aws", "hosts") if s in steps]
    if dev_steps and dev is None:
        warnings.append(f"{', '.join(dev_steps)}: falta {DEV_PROPS}")
    elif dev is not None:
        if "port" in steps:
            port = read_service_port(repo / PARAMS_JSON)
            if port is None:
                warnings.append(f"port: sin service_port en {PARAMS_JSON}")
            else:
                apply(dev, *step_port(dev.text, port))
        if "db" in steps:
            apply(dev, *step_db(dev.text))
        if "aws" in steps:
            apply(dev, *step_aws(dev.text, region))
        if "hosts" in steps:
            app_path = repo / APP_PROPS
            main = parse_props(read_text(app_path)) if app_path.is_file() else {}
            text, changes, host_warnings = step_hosts(dev.text, main, port_keys)
            apply(dev, text, changes)
            warnings.extend(f"hosts: {w}" for w in host_warnings)

    if "password" in steps:
        java_dir = repo / JAVA_SRC
        if java_dir.is_dir():
            for java in sorted(java_dir.rglob("*.java")):
                try:
                    content = read_text(java)
                except OSError:
                    continue
                if "setPassword(getSecretPassword())" not in content:
                    continue
                if "dataSourcePassword" not in content:
                    warnings.append(f"password: {java.name} sin campo dataSourcePassword")
                    continue
                edit = FileEdit(java, content, content)
                edits[java] = edit
                apply(edit, *step_password_java(content))

    return [e for e in edits.values() if e.changed], warnings


# ---------------------------------------------------- configuraciones de IDE

_CONFIG_NAME_PREFIX = re.compile(r"^yappy-trnxd-(?:backend-)?")

_REMOTE_TEMPLATE = """<component name="ProjectRunConfigurationManager">
  <configuration default="false" name="{name}" type="Remote" singleton="false">
    <module name="{module}" />
    <option name="USE_SOCKET_TRANSPORT" value="true" />
    <option name="SERVER_MODE" value="false" />
    <option name="SHMEM_ADDRESS" />
    <option name="HOST" value="localhost" />
    <option name="PORT" value="{port}" />
    <option name="AUTO_RESTART" value="false" />
    <RunnerSettings RunnerId="Debug">
      <option name="DEBUG_PORT" value="{port}" />
      <option name="LOCAL" value="false" />
    </RunnerSettings>
    <method v="2" />
  </configuration>
</component>
"""

_COMPOUND_TEMPLATE = """<component name="ProjectRunConfigurationManager">
  <configuration default="false" name="{name}" type="CompoundRunConfigurationType">
{items}
    <method v="2" />
  </configuration>
</component>
"""

COMPOUND_NAME = "debug-all"


def ide_config_name(repo_name: str) -> str:
    return "debug-" + _CONFIG_NAME_PREFIX.sub("", repo_name)


def ide_file_name(config_name: str) -> str:
    """IntelliJ guarda `debug-x` como `debug_x.xml`."""
    return re.sub(r"[^A-Za-z0-9_]", "_", config_name) + ".xml"


def ide_modules(root: Path) -> list[str]:
    """Nombres de los modulos del proyecto IntelliJ (`.idea/modules.xml`)."""
    from xml.etree import ElementTree

    try:
        tree = ElementTree.parse(root / IDE_MODULES)
    except (OSError, ElementTree.ParseError):
        return []
    names: list[str] = []
    for module in tree.iter("module"):
        filepath = module.get("filepath", "")
        if filepath.endswith(".iml"):
            names.append(filepath.rsplit("/", 1)[-1][: -len(".iml")])
    return names


def _pick_module(repo_name: str, modules: list[str]) -> str:
    """Modulo propio del servicio si existe (Maven importado); si no, el primero."""
    short = _CONFIG_NAME_PREFIX.sub("", repo_name)
    for candidate in (repo_name, short):
        if candidate in modules:
            return candidate
    return modules[0]


def plan_ide(root: Path, apps: list[str], start_port: int) -> tuple[list[FileEdit], list[str]]:
    """Configuraciones Remote JVM Debug (una por app) + Compound `debug-all`.

    `apps` son los nombres de carpeta en el mismo orden en que `mrun --debug`
    les asigna puertos (alfabetico, desde `start_port`).
    """
    if not (root / ".idea").is_dir():
        return [], [f"ide: no hay {root / '.idea'} (abri la carpeta en IntelliJ primero)"]
    modules = ide_modules(root)
    if not modules:
        return [], [f"ide: sin modulos en {IDE_MODULES}"]
    if not apps:
        return [], []

    directory = root / IDE_DIR
    desired: dict[Path, tuple[str, str]] = {}
    names: list[str] = []
    for index, app in enumerate(apps):
        name = ide_config_name(app)
        names.append(name)
        port = start_port + index
        text = _REMOTE_TEMPLATE.format(name=name, module=_pick_module(app, modules), port=port)
        desired[directory / ide_file_name(name)] = (text, f"{name}: puerto {port}")
    items = "\n".join(f'    <toRun name="{n}" type="Remote" />' for n in names)
    desired[directory / ide_file_name(COMPOUND_NAME)] = (
        _COMPOUND_TEMPLATE.format(name=COMPOUND_NAME, items=items),
        f"{COMPOUND_NAME}: {', '.join(names)}",
    )

    edits: list[FileEdit] = []
    for path, (text, label) in desired.items():
        existed = path.is_file()
        current = read_text(path) if existed else ""
        if existed and current == text:
            continue
        edit = FileEdit(path, current, text, existed=existed)
        edit.changes.append(Change("ide", path.name, "(nuevo)" if not existed else "(distinto)", label))
        edits.append(edit)
    return edits, []


# -------------------------------------------------------- estado / revertir

def load_state(path: Path) -> dict[str, dict[str, str]]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(path: Path, state: dict[str, dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def write_edits(edits: list[FileEdit], state: dict[str, dict[str, str]]) -> None:
    """Escribe y recuerda el original (el mas antiguo que sigamos controlando)."""
    for edit in edits:
        key = str(edit.path.resolve())
        previous = state.get(key)
        if previous and previous["applied"] == sha(edit.original):
            entry = dict(previous)  # re-ejecucion: conserva el original real
        elif edit.existed:
            entry = {"original": edit.original}
        else:
            entry = {"original": "", "created": "1"}
        edit.path.parent.mkdir(parents=True, exist_ok=True)
        write_text(edit.path, edit.text)
        entry["applied"] = sha(edit.text)
        state[key] = entry


def _revert_key(key: str, state: dict[str, dict[str, str]], *, force: bool, dry_run: bool
                ) -> tuple[Path, str, str]:
    path = Path(key)
    entry = state[key]
    created = bool(entry.get("created"))
    if not path.is_file():
        state.pop(key)
        return path, "SKIP", "el archivo ya no existe"
    if sha(read_text(path)) != entry["applied"] and not force:
        return path, "SKIP", "cambio despues de mlocal (usa --force)"
    if not dry_run:
        if created:
            path.unlink()
        else:
            write_text(path, entry["original"])
        state.pop(key)
    return path, "OK", "eliminado (lo creo mlocal)" if created else "restaurado"


def revert_repo(repo: Path, state: dict[str, dict[str, str]], *, force: bool, dry_run: bool
                ) -> list[tuple[Path, str, str]]:
    """Restaura los archivos de `repo` guardados en el estado.

    Devuelve (archivo, estado, detalle) con estado OK | SKIP. Un archivo que
    cambio despues de `mlocal` (por ejemplo, ediciones tuyas) no se pisa sin
    `--force`.
    """
    prefix = str(repo.resolve())
    keys = sorted(k for k in state if k == prefix or k.startswith(prefix + "\\")
                  or k.startswith(prefix + "/"))
    return [_revert_key(k, state, force=force, dry_run=dry_run) for k in keys]


def revert_ide(root: Path, apps: list[str], state: dict[str, dict[str, str]], *, force: bool,
               dry_run: bool) -> list[tuple[Path, str, str]]:
    """Revierte las configuraciones de IDE de `apps`; el Compound solo si ya no quedan hijas."""
    directory = (root / IDE_DIR).resolve()
    results: list[tuple[Path, str, str]] = []
    for app in apps:
        key = str(directory / ide_file_name(ide_config_name(app)))
        if key in state:
            results.append(_revert_key(key, state, force=force, dry_run=dry_run))
    compound = str(directory / ide_file_name(COMPOUND_NAME))
    reverted = {str(path) for path, status, _ in results if status == "OK"}
    remaining = [k for k in state
                 if k.startswith(str(directory)) and k != compound and k not in reverted]
    if compound in state and not remaining:
        results.append(_revert_key(compound, state, force=force, dry_run=dry_run))
    return results