#!/usr/bin/env python3
"""Set up everything needed to run the test suites.

    python3 setup_tests.py            # set up (safe to re-run)
    python3 setup_tests.py --recreate # delete .venv and start fresh

Steps:
  1. check Node.js >= 18 and npm are installed
  2. npm install (Node dependencies, incl. sharp used by the server tests)
  3. create the Python virtualenv in .venv
  4. pip install -r requirements.txt into it
  5. download the Playwright Chromium browser
  6. create .env from .env.example if it does not exist, and check
     whether OPENROUTER_API_KEY is set (needed only for live tests)

Uses only the Python standard library, so it runs before anything is installed.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
BIN = VENV / ("Scripts" if os.name == "nt" else "bin")
PYTHON = BIN / ("python.exe" if os.name == "nt" else "python")
MIN_PYTHON = (3, 9)
MIN_NODE = 18


def step(msg: str) -> None:
    print(f"\n==> {msg}", flush=True)


def fail(msg: str) -> None:
    print(f"\nERROR: {msg}", file=sys.stderr)
    sys.exit(1)


def run(*cmd: str | Path) -> None:
    print("   $", " ".join(str(c) for c in cmd), flush=True)
    try:
        subprocess.run([str(c) for c in cmd], cwd=ROOT, check=True)
    except subprocess.CalledProcessError as e:
        fail(f"command failed with exit code {e.returncode}")


def check_python() -> None:
    if sys.version_info < MIN_PYTHON:
        fail(f"Python {'.'.join(map(str, MIN_PYTHON))}+ required, found {sys.version.split()[0]}")


def check_node() -> str:
    step("Checking Node.js")
    node = shutil.which("node")
    npm = shutil.which("npm")
    if not node or not npm:
        fail("Node.js and npm are required: https://nodejs.org/")
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip()
    major = int(re.match(r"v(\d+)", version).group(1))
    if major < MIN_NODE:
        fail(f"Node.js {MIN_NODE}+ required (built-in fetch), found {version}")
    print(f"   node {version}")
    return npm


def install_node_deps(npm: str) -> None:
    step("Installing Node dependencies")
    run(npm, "install")


def create_venv(recreate: bool) -> None:
    if recreate and VENV.exists():
        step("Removing existing .venv")
        shutil.rmtree(VENV)
    if PYTHON.exists():
        step(f"Using existing virtualenv {VENV.relative_to(ROOT)}")
        return
    step(f"Creating virtualenv {VENV.relative_to(ROOT)}")
    venv.EnvBuilder(with_pip=True).create(VENV)


def install_python_deps() -> None:
    step("Installing Python packages from requirements.txt")
    run(PYTHON, "-m", "pip", "install", "--quiet", "--upgrade", "pip")
    run(PYTHON, "-m", "pip", "install", "--quiet", "-r", ROOT / "requirements.txt")


def install_browser() -> None:
    step("Installing Playwright Chromium")
    run(PYTHON, "-m", "playwright", "install", "chromium")


def check_env_file() -> bool:
    step("Checking .env")
    env, example = ROOT / ".env", ROOT / ".env.example"
    if not env.exists() and example.exists():
        shutil.copy(example, env)
        print("   created .env from .env.example")
    text = env.read_text() if env.exists() else ""
    match = re.search(r"^OPENROUTER_API_KEY=(.*)$", text, re.M)
    value = match.group(1).strip().strip("'\"") if match else ""
    has_key = bool(value) and "your_openrouter_api_key" not in value
    if has_key:
        print("   OPENROUTER_API_KEY is set — live tests can run")
    else:
        print("   OPENROUTER_API_KEY is not set — live tests will be skipped.")
        print("   Add a key to .env to enable them: OPENROUTER_API_KEY=sk-or-...")
    return has_key


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--recreate", action="store_true", help="delete and recreate .venv")
    args = parser.parse_args()

    check_python()
    npm = check_node()
    install_node_deps(npm)
    create_venv(args.recreate)
    install_python_deps()
    install_browser()
    check_env_file()

    print("\nDone. Run the tests with:")
    print("   npm test            # server tests")
    print("   npm run test:e2e    # browser tests (mocked API)")
    print("   npm run test:live   # browser tests (real API, uses credits)")
    print("   npm run test:all    # everything")


if __name__ == "__main__":
    main()
