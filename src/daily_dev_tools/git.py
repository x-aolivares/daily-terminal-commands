"""Helpers de git para no repetir subprocess en cada comando."""
from __future__ import annotations

import subprocess
import sys


def git(*args: str) -> int:
    """Corre git con la salida pegada a la terminal. Devuelve el exit code."""
    return subprocess.run(["git", *args]).returncode


def must(rc: int) -> None:
    """Corta acá si el paso anterior falló (ej: fetch sin red)."""
    if rc:
        raise SystemExit(rc)


def capture(*args: str, capture_subprocess: str = "git") -> str:
    """Corre git/devuelve stdout limpio. Lanza si falla."""
    out = subprocess.run(
        [capture_subprocess, *args], capture_output=True, text=True, check=True
    )
    return out.stdout.strip()


def current_branch() -> str:
    return capture("rev-parse", "--abbrev-ref", "HEAD")


def repo_root() -> str:
    return capture("rev-parse", "--show-toplevel")


# --------------------------------------------------------- comandos masivos

def run_git(cwd: str, *args: str, capture_output: bool = True) -> subprocess.CompletedProcess:
    """Corre git en otro directorio sin cambiar el cwd del proceso."""
    if not capture_output:
        # Mantiene el orden cuando la salida de ddt va a un pipe/archivo.
        sys.stdout.flush()
        sys.stderr.flush()
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=capture_output,
        text=True,
    )


def git_in(cwd: str, *args: str) -> int:
    return run_git(cwd, *args, capture_output=False).returncode


def capture_in(cwd: str, *args: str) -> str:
    return run_git(cwd, *args).stdout.strip()


def branch_exists(repo: str, branch: str, *, remote: str | None = None) -> bool:
    ref = f"refs/remotes/{remote}/{branch}" if remote else f"refs/heads/{branch}"
    return run_git(repo, "show-ref", "--verify", "--quiet", ref).returncode == 0


def remote_branch_exists(repo: str, remote: str, branch: str) -> bool:
    return run_git(
        repo, "ls-remote", "--exit-code", "--heads", remote, branch
    ).returncode == 0


def fetch_branch(repo: str, remote: str, branch: str) -> bool:
    return run_git(repo, "fetch", remote, branch).returncode == 0


def is_valid_branch(name: str) -> bool:
    return subprocess.run(
        ["git", "check-ref-format", "--branch", name],
        capture_output=True,
        text=True,
    ).returncode == 0
