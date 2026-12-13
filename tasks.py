"""Project commands, usable without `make` (Windows): python tasks.py <command>."""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def tool(name: str) -> str:
    found = shutil.which(name)
    if not found:
        sys.exit(f"Outil introuvable : {name}. Installez-le puis relancez.")
    return found


def backend(*args: str) -> None:
    subprocess.run([tool("uv"), "run", *args], cwd=BACKEND, check=True)


def frontend(*args: str) -> None:
    subprocess.run([tool("npm"), *args], cwd=FRONTEND, check=True)


def install_frontend() -> None:
    # `install`, not `ci`: `ci` deletes node_modules first, so one file locked by an editor or an
    # antivirus leaves a half-deleted folder. `install` only repairs what is missing.
    frontend("install")


def ensure_frontend() -> None:
    tools = FRONTEND / "node_modules" / ".bin"
    if not all(shutil.which(name, path=str(tools)) for name in ("tsc", "vite")):
        print("Dépendances de l’interface incomplètes : installation…", flush=True)
        install_frontend()


def setup() -> None:
    subprocess.run([tool("uv"), "sync"], cwd=BACKEND, check=True)
    install_frontend()


def seed() -> None:
    backend("python", "-m", "app.cli", "seed")


def solve_demo() -> None:
    backend("python", "-m", "app.cli", "solve-demo")


def build() -> None:
    ensure_frontend()
    frontend("run", "build")


def serve() -> None:
    """Single server on http://127.0.0.1:8000 serving the API and the built UI."""
    seed()
    build()
    backend("uvicorn", "app.main:app", "--port", "8000")


def dev() -> None:
    """API with reload on :8000 and Vite on :5173. Ctrl+C stops both."""
    seed()
    ensure_frontend()
    api = subprocess.Popen([tool("uv"), "run", "uvicorn", "app.main:app", "--reload", "--port", "8000"], cwd=BACKEND)
    try:
        frontend("run", "dev")
    finally:
        api.terminate()


def test() -> None:
    backend("pytest", "--cov=app", "--cov-report=term")
    frontend("run", "test")


def lint() -> None:
    backend("ruff", "check", "app", "tests")
    backend("mypy", "app")
    frontend("run", "typecheck")
    frontend("run", "lint")


def e2e() -> None:
    """Browser test against a running `serve` (uses the installed Edge)."""
    frontend("run", "e2e")


COMMANDS = {
    "setup": setup,
    "dev": dev,
    "serve": serve,
    "seed": seed,
    "solve-demo": solve_demo,
    "build": build,
    "test": test,
    "lint": lint,
    "e2e": e2e,
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMMANDS:
        sys.exit("Usage : python tasks.py " + " | ".join(COMMANDS))
    try:
        COMMANDS[sys.argv[1]]()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
    except KeyboardInterrupt:
        pass
