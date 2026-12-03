"""Actualización de versiones en pom.xml preservando comentarios y formato."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

JAVA_PROPERTIES = (
    "java.version",
    "maven.compiler.source",
    "maven.compiler.target",
    "maven.compiler.release",
)


@dataclass(frozen=True)
class PomChange:
    property: str
    old: str
    new: str


def _read(path: Path) -> str:
    # newline="" conserva CRLF/LF original.
    with path.open("r", encoding="utf-8", newline="") as file:
        return file.read()


def _write(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        file.write(text)


def _replace_tag(text: str, tag: str, new_value: str, kind: str,
                 changes: list[PomChange]) -> str:
    pattern = re.compile(rf"(<{re.escape(tag)}>)([^<]*)(</{re.escape(tag)}>)")

    def replace(match: re.Match[str]) -> str:
        old = match.group(2)
        if old != new_value:
            changes.append(PomChange(kind, old, new_value))
        return f"{match.group(1)}{new_value}{match.group(3)}"

    return pattern.sub(replace, text)


def bump_pom(
    path: Path,
    *,
    version: str,
    java_version: str,
    properties: tuple[str, ...],
    dry_run: bool = False,
) -> list[PomChange]:
    """Actualiza propiedades, parent interno y versión propia del proyecto."""
    text = _read(path)
    original = text
    changes: list[PomChange] = []

    for prop in properties:
        text = _replace_tag(text, prop, version, prop, changes)

    for prop in JAVA_PROPERTIES:
        text = _replace_tag(text, prop, java_version, prop, changes)

    def update_parent(match: re.Match[str]) -> str:
        block = match.group(0)
        if "spring-boot" in block or "org.springframework" in block:
            return block

        def update_version(version_match: re.Match[str]) -> str:
            old = version_match.group(2)
            if old != version:
                changes.append(PomChange("parent.version", old, version))
            return f"{version_match.group(1)}{version}{version_match.group(3)}"

        return re.sub(
            r"(<version>)([^<]*)(</version>)",
            update_version,
            block,
            count=1,
        )

    text = re.sub(r"<parent>.*?</parent>", update_parent, text, flags=re.DOTALL)

    lines = text.splitlines(keepends=True)
    output: list[str] = []
    in_parent = False
    in_dependencies = False
    version_done = False

    for line in lines:
        if "<parent>" in line:
            in_parent = True
        if "</parent>" in line:
            in_parent = False
            output.append(line)
            continue

        if "<dependencies>" in line:
            in_dependencies = True
        if "</dependencies>" in line:
            in_dependencies = False

        if not in_parent and not in_dependencies and not version_done:
            match = re.search(r"<version>([^<]*)</version>", line)
            if match:
                old = match.group(1)
                if old != version:
                    line = re.sub(
                        r"(<version>)[^<]*(</version>)",
                        rf"\g<1>{version}\g<2>",
                        line,
                        count=1,
                    )
                    changes.append(PomChange("project.version", old, version))
                version_done = True

        output.append(line)

    text = "".join(output)
    if text != original and not dry_run:
        _write(path, text)
    return changes
