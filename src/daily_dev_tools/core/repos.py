"""Descubrimiento de repos/proyectos dentro de un workspace."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..config import to_native_path, to_path


class PatternError(ValueError):
    """El patrón de repositorios no es una regex válida."""


@dataclass(frozen=True)
class Repo:
    path: Path
    name: str

    @property
    def pom(self) -> Path:
        return self.path / "pom.xml"

    @property
    def key(self) -> str:
        return project_key(self.path)


def compile_pattern(raw: str) -> re.Pattern[str]:
    try:
        return re.compile(raw)
    except re.error as exc:
        raise PatternError(f"regex inválida {raw!r}: {exc}") from exc


def project_key(path: Path | str) -> str:
    """Clave estable para estado: ruta absoluta en formato nativo."""
    return to_native_path(Path(path).resolve())


def has_main_class(project: Path) -> bool:
    """Equivalente al `grep -rlq "public static void main"` del .sh."""
    source = project / "src" / "main" / "java"
    if not source.is_dir():
        return False
    for file in source.rglob("*.java"):
        try:
            text = file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "public static void main" in text:
            return True
    return False


def discover(
    root: Path | str,
    pattern: re.Pattern[str],
    *,
    require_git: bool = False,
    require_pom: bool = False,
    require_main: bool = False,
) -> list[Repo]:
    """Carpetas de primer nivel que matchean el patrón y los filtros."""
    base = to_path(root)
    if not base.is_dir():
        raise FileNotFoundError(f"no existe el directorio base: {base}")

    found: list[Repo] = []
    for entry in sorted(base.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        if not pattern.search(entry.name):
            continue
        if require_git and not (entry / ".git").exists():
            continue
        if require_pom and not (entry / "pom.xml").is_file():
            continue
        if require_main and not has_main_class(entry):
            continue
        found.append(Repo(path=entry, name=entry.name))
    return found
