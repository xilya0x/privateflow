#!/usr/bin/env python3
"""
PrivateFlow launcher for Ubuntu/Debian (PEP 668 safe).
Creates .venv next to this file, installs deps there, starts the API.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
VENV = ROOT / ".venv"


def venv_python() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def ensure_venv() -> Path:
    py = venv_python()
    if py.exists():
        return py

    print("Creating virtual environment at", VENV)
    r = subprocess.run([sys.executable, "-m", "venv", str(VENV)])
    if r.returncode != 0 or not py.exists():
        print("")
        print("Could not create venv. On Ubuntu/Debian run:")
        print("  sudo apt update")
        print("  sudo apt install -y python3-venv python3-full python3-pip")
        print("Then run again:")
        print("  python3 start.py")
        print("")
        sys.exit(1)
    return py


def ensure_deps(py: Path) -> None:
    marker = VENV / ".deps_ok"
    if marker.exists():
        # still verify critical import
        r = subprocess.run([str(py), "-c", "import fastapi,uvicorn,web3,eth_account,httpx"], capture_output=True)
        if r.returncode == 0:
            return

    print("Installing dependencies into .venv (first run may take a minute)...")
    subprocess.check_call([str(py), "-m", "pip", "install", "--upgrade", "pip"])
    req = BACKEND / "requirements.txt"
    if req.exists():
        subprocess.check_call([str(py), "-m", "pip", "install", "-r", str(req)])
    else:
        subprocess.check_call([
            str(py), "-m", "pip", "install",
            "fastapi", "uvicorn", "pydantic", "eth-account", "web3", "httpx", "base58",
        ])
    marker.write_text("ok\n")


def main() -> None:
    if not BACKEND.is_dir():
        print("backend/ folder missing. Unzip the full privateflow folder.")
        sys.exit(1)

    py = ensure_venv()
    ensure_deps(py)

    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND) + os.pathsep + env.get("PYTHONPATH", "")

    print("")
    print("  PrivateFlow is starting")
    print("  Open -> http://127.0.0.1:8787")
    print("  Stop  -> Ctrl+C")
    print("")

    # Run uvicorn with the venv interpreter (no system pip)
    os.chdir(BACKEND)
    cmd = [
        str(py), "-m", "uvicorn", "main:app",
        "--host", "127.0.0.1",
        "--port", "8787",
    ]
    if os.name == "nt":
        # exec on Windows splits paths with spaces and detaches the console
        try:
            sys.exit(subprocess.call(cmd, env=env))
        except KeyboardInterrupt:
            sys.exit(0)
    os.execvpe(str(py), cmd, env)


if __name__ == "__main__":
    main()
