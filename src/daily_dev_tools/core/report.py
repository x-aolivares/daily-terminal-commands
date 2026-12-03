"""Resultado de una ejecución por proyecto y resumen final."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Status(str, Enum):
    OK = "OK"
    SKIP = "SKIP"
    FAIL = "FAIL"
    TIMEOUT = "TIMEOUT"
    DRY = "DRY"


_ICONS = {
    Status.OK: "✔",
    Status.SKIP: "↪",
    Status.FAIL: "❌",
    Status.TIMEOUT: "⏱",
    Status.DRY: "ℹ",
}


@dataclass(frozen=True)
class Result:
    name: str
    status: Status
    detail: str = ""


@dataclass
class Report:
    title: str = "Resumen"
    results: list[Result] = field(default_factory=list)

    def add(self, result: Result) -> None:
        self.results.append(result)

    @property
    def failed(self) -> list[Result]:
        return [r for r in self.results if r.status in (Status.FAIL, Status.TIMEOUT)]

    def print_summary(self) -> None:
        if not self.results:
            return
        print()
        print("=" * 58)
        print(f"📊 {self.title}")
        print("=" * 58)
        for result in self.results:
            icon = _ICONS.get(result.status, "?")
            detail = f"  ({result.detail})" if result.detail else ""
            print(f"  {icon} {result.status.value:<7} {result.name}{detail}")
        print("=" * 58)

        if self.failed:
            print(f"  {len(self.failed)} proyecto(s) con error.")
        else:
            print("  Todo OK.")

    def exit_code(self) -> int:
        return 1 if self.failed else 0
