#!/usr/bin/env python3
"""Build the self-contained FastAPI runtime used by the desktop application."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


WORKBENCH_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = WORKBENCH_ROOT.parent
OUTPUT_ROOT = WORKBENCH_ROOT / "desktop" / "runtime"
BUILD_ROOT = WORKBENCH_ROOT / "desktop" / ".pyinstaller"
SAMPLE_RUN = REPOSITORY_ROOT / "outputs" / "demo-login"


def data_argument(source: Path, destination: str) -> str:
    return f"{source}{';' if sys.platform == 'win32' else ':'}{destination}"


def main() -> int:
    frontend = WORKBENCH_ROOT / "backend" / "app" / "static" / "index.html"
    if not frontend.is_file():
        raise SystemExit("Frontend build is missing; run npm run build --prefix frontend first.")
    if not (SAMPLE_RUN / "output" / "test-cases.json").is_file():
        raise SystemExit(f"Demo sample run is missing: {SAMPLE_RUN}")
    shutil.rmtree(OUTPUT_ROOT, ignore_errors=True)
    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
    runtime_name = "ai-test-case-workbench-tool"
    executable_name = f"{runtime_name}.exe" if sys.platform == "win32" else runtime_name
    executable = OUTPUT_ROOT / runtime_name / executable_name
    command = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
        "--name", runtime_name, "--distpath", str(OUTPUT_ROOT),
        "--workpath", str(BUILD_ROOT / "work"), "--specpath", str(BUILD_ROOT),
        "--paths", str(WORKBENCH_ROOT / "backend"), "--collect-all", "uvicorn",
        "--collect-all", "lxml",
        "--collect-submodules", "xml",
        "--add-data", data_argument(WORKBENCH_ROOT / "backend" / "app" / "static", "app/static"),
        "--add-data", data_argument(REPOSITORY_ROOT / "outputs" / "generate-test-cases", "outputs/generate-test-cases"),
        "--add-data", data_argument(SAMPLE_RUN, "outputs/demo-login"),
        "--add-data", data_argument(WORKBENCH_ROOT / "scripts" / "workbench_cli.py", "scripts"),
        "--add-data", data_argument(WORKBENCH_ROOT / "scripts" / "workbench_mcp.py", "scripts"),
        str(WORKBENCH_ROOT / "backend" / "runtime_entry.py"),
    ]
    completed = subprocess.run(command, cwd=REPOSITORY_ROOT, check=False)
    if completed.returncode:
        return completed.returncode
    if not executable.is_file():
        raise SystemExit(f"Expected runtime was not created: {executable}")
    if sys.platform != "win32":
        executable.chmod(0o755)
    shutil.rmtree(BUILD_ROOT, ignore_errors=True)
    print(executable)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
