"""Rutas del paquete y de la config del usuario."""
from __future__ import annotations

import os
import re
import shutil
import sys
import sysconfig
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

PACKAGE_DIR = Path(__file__).resolve().parent
COMMANDS_DIR = PACKAGE_DIR / "commands"
REPO_ROOT = PACKAGE_DIR.parents[1]

CONFIG_DIR = Path.home() / ".config" / "ddt"
SHORTCUTS_FILE = CONFIG_DIR / "shortcuts.sh"

BASHRC = Path.home() / ".bashrc"
BASH_PROFILE = Path.home() / ".bash_profile"


def scripts_dir() -> Path:
    """Directorio donde pip dejó el binario `ddt`.

    No es el padre de sys.executable: en Windows el instalador pone python.exe
    en la raíz y los binarios en `Scripts/`, y pip a veces instala en el user
    site (`AppData/Roaming/...`) en vez del Python del sistema. Por eso se
    busca el binario de verdad entre todos los schemes de pip.
    """
    for candidate in _candidates():
        if _has_ddt(candidate):
            return candidate
    return Path(sysconfig.get_path("scripts"))


def _has_ddt(directory: Path) -> bool:
    return (directory / "ddt.exe").exists() or (directory / "ddt").exists()


def _candidates() -> list[Path]:
    found: list[Path] = []
    if which := shutil.which("ddt"):
        found.append(Path(which).parent)

    schemes = sysconfig.get_scheme_names()
    ordered = sorted(schemes, key=lambda s: (s != sysconfig.get_default_scheme(),
                                             not s.endswith("_user")))
    for scheme in ordered:
        try:
            found.append(Path(sysconfig.get_path("scripts", scheme=scheme)))
        except (KeyError, ValueError):
            pass

    if len(sys.argv) > 1 and sys.argv[0] not in ("", "-c"):
        arg0 = Path(sys.argv[0]).resolve()
        if arg0.name.startswith("ddt"):
            found.append(arg0.parent)

    found.append(Path(sys.executable).resolve().parent / "Scripts")

    unique: list[Path] = []
    for path in found:
        if path not in unique:
            unique.append(path)
    return unique


def shell_path(path: Path) -> str:
    """Ruta en formato de la shell.

    En Windows hay que usar `/c/Users/...` y nunca `C:/Users/...`: el `:` del
    disco se confunde con el separador de PATH (MSYS convierte el PATH de
    Windows a POSIX al arrancar, y nosotros hacemos lo mismo acá).
    """
    s = str(path)
    if os.name == "nt":
        s = s.replace("\\", "/")
        if len(s) >= 2 and s[1] == ":":
            s = f"/{s[0].lower()}{s[2:]}"
    return s


def path_entry() -> str:
    """El Scripts/ del intérprete, listo para meter en el PATH de la shell."""
    return shell_path(scripts_dir())


def short(path: Path) -> str:
    """Ruta abreviada para mostrar en mensajes."""
    try:
        return str(path).replace(str(Path.home()), "~").replace("\\", "/")
    except ValueError:
        return str(path)


# --------------------------------------------------------------- configuración

DEFAULT_WORKTREES_WIN = "C:/Development/worktrees"
DEFAULT_AWS_PROFILE = "US_WEST_1"
DEFAULT_AWS_REGION = "us-west-1"
DEFAULT_SPRING_PROFILE = "dev"
DEFAULT_JAVA_VERSION = "25"

_SHELL_DRIVE_RE = re.compile(r"^/([A-Za-z])/(.*)$")
_SHELL_DRIVE_ROOT_RE = re.compile(r"^/([A-Za-z])$")


@dataclass(frozen=True)
class Settings:
    java_home: Path | None
    java_version: str
    workspace_path: Path | None
    worktree_path: Path
    aws_profile: str
    aws_region: str
    spring_profile: str
    run_apps_log_dir: Path | None
    pom_version_properties: tuple[str, ...] = ()


def to_native_path(raw: str | os.PathLike[str]) -> str:
    """Convierte una ruta de Git Bash a una que entienden los binarios nativos.

    En Windows: `/c/Development/worktrees` -> `C:/Development/worktrees`.
    En Linux/macOS no toca nada.
    """
    path = os.path.expanduser(str(raw))
    if os.name != "nt":
        return path

    normalized = path.replace("\\", "/")
    match = _SHELL_DRIVE_RE.match(normalized)
    if match:
        return f"{match.group(1).upper()}:/{match.group(2)}"
    root = _SHELL_DRIVE_ROOT_RE.match(normalized)
    if root:
        return f"{root.group(1).upper()}:/"
    return normalized


def to_path(raw: str | os.PathLike[str]) -> Path:
    """Normaliza una ruta de configuración y la devuelve como Path."""
    return Path(to_native_path(raw))


def resolve_path(raw: str | os.PathLike[str] | None, *, base: Path | None = None) -> Path | None:
    """Resuelve una ruta relativa contra `base` (o el directorio actual)."""
    if raw is None or str(raw).strip() == "":
        return None
    path = to_path(raw)
    if not path.is_absolute():
        path = (base or Path.cwd()) / path
    return path.resolve()


def _env_file_values() -> dict[str, str]:
    """Lee los .env soportados, del menos específico al más específico.

    Precedencia final (menor a mayor):
      ~/.config/ddt/config.env  <  <repo>/.env  <  ./.env
    Las variables reales del proceso se resuelven aparte para respetar la
    semántica histórica del proyecto (el entorno gana sobre el .env).
    """
    values: dict[str, str] = {}
    for file in (CONFIG_DIR / "config.env", REPO_ROOT / ".env", Path.cwd() / ".env"):
        if not file.is_file():
            continue
        try:
            loaded = dotenv_values(file)
        except OSError:
            continue
        for key, value in loaded.items():
            if value is not None and value != "":
                values[key] = value
    return values


def _setting(files: dict[str, str], name: str, default: str) -> str:
    """Entorno real > .env > default."""
    if name in os.environ and os.environ[name] != "":
        return os.environ[name]
    return files.get(name, default)


def _pom_version_properties(files: dict[str, str]) -> tuple[str, ...]:
    raw = _setting(files, "POM_VERSION_PROPERTIES", "")
    return tuple(p.strip() for p in re.split(r"[,\s]+", raw) if p.strip())


def _find_jdk25() -> Path | None:
    """Busca un JDK 25 en ~/.jdks (el setup que usaban los .sh)."""
    if os.name != "nt":
        return None
    jdks = Path.home() / ".jdks"
    if not jdks.is_dir():
        return None
    candidates = sorted(
        (p for p in jdks.iterdir() if p.is_dir() and p.name.lower().startswith("jdk25")),
        reverse=True,
    )
    for candidate in candidates:
        if (candidate / "bin" / "java.exe").exists():
            return candidate
    return None


def _java_home(files: dict[str, str]) -> Path | None:
    """JAVA_HOME para Maven.

    Prioridad:
      1. DDT_JAVA_HOME explícito (entorno o .env).
      2. JAVA_HOME del .env (config del proyecto).
      3. JDK 25 autodetectado en ~/.jdks.
      4. JAVA_HOME del proceso.
    """
    explicit = os.environ.get("DDT_JAVA_HOME") or files.get("DDT_JAVA_HOME")
    if explicit:
        return to_path(explicit)

    from_file = files.get("JAVA_HOME")
    if from_file:
        return to_path(from_file)

    found = _find_jdk25()
    if found is not None:
        return found

    ambient = os.environ.get("JAVA_HOME")
    return to_path(ambient) if ambient else None


def load_settings() -> Settings:
    """Configuración única para build, worktrees, sync y servicios."""
    files = _env_file_values()

    workspace = _setting(files, "WORKSPACE_PATH", "")
    worktree = _setting(
        files,
        "WORKTREE_PATH",
        _setting(files, "WORKTREES_PATH", DEFAULT_WORKTREES_WIN if os.name == "nt" else
                 str(Path.home() / "worktrees")),
    )
    log_dir = _setting(files, "RUN_APPS_LOG_DIR", "")

    return Settings(
        java_home=_java_home(files),
        java_version=_setting(files, "JAVA_VERSION", DEFAULT_JAVA_VERSION),
        workspace_path=to_path(workspace) if workspace else None,
        worktree_path=to_path(worktree),
        aws_profile=_setting(files, "AWS_PROFILE", DEFAULT_AWS_PROFILE),
        aws_region=_setting(files, "AWS_REGION", DEFAULT_AWS_REGION),
        spring_profile=_setting(files, "SPRING_PROFILES_ACTIVE", DEFAULT_SPRING_PROFILE),
        run_apps_log_dir=to_path(log_dir) if log_dir else None,
        pom_version_properties=_pom_version_properties(files),
    )
