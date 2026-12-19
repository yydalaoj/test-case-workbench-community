#!/usr/bin/env python3
"""Entry point used by source development and the frozen desktop runtime."""

from __future__ import annotations

import argparse
import errno
import json
import multiprocessing
import os
import runpy
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from app.runtime_identity import RUNTIME_VERSION


def run_python_script(script: Path, arguments: list[str]) -> int:
    """Execute bundled Skill scripts when a frozen process calls sys.executable."""
    if not script.is_file():
        print(f"Python script not found: {script}", file=sys.stderr)
        return 2
    sys.path.insert(0, str(script.parent))
    sys.argv = [str(script), *arguments]
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit as exc:
        return int(exc.code or 0) if isinstance(exc.code, (int, type(None))) else 1
    return 0


def bundled_path(*parts: str) -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return root.joinpath(*parts)


def default_data_root() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "AI Test Case Workbench Community" / "data"


def configure_utf8_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def service_url() -> str:
    return os.environ.get("TEST_CASE_WORKBENCH_URL", "http://127.0.0.1:8765").rstrip("/")


def service_address() -> tuple[str, int]:
    value = urllib.parse.urlparse(service_url())
    if (value.scheme != "http" or value.hostname not in {"127.0.0.1", "localhost"}
            or value.username or value.password or value.path or value.query or value.fragment):
        raise RuntimeError("内置服务地址必须是 http://127.0.0.1:端口 或 http://localhost:端口")
    return "127.0.0.1", value.port or 80


def data_root() -> Path:
    return Path(os.environ["WORKBENCH_DATA_ROOT"]).expanduser().resolve()


def service_health(url: str | None = None) -> dict | None:
    if url is None:
        service_address()
        url = service_url()
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=1) as response:
            value = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError("目标端口已被其他 HTTP 服务占用") from exc
    except (OSError, urllib.error.URLError):
        return None
    except ValueError as exc:
        raise RuntimeError("目标端口返回的不是工作台健康信息") from exc
    if not (isinstance(value, dict) and value.get("ok") and value.get("skillAvailable")
            and "model-api" in value.get("engines", [])):
        raise RuntimeError("目标端口不是可用的工作台服务")
    return value


def service_available() -> bool:
    value = service_health()
    if value is None:
        return False
    if value.get("runtimeVersion") != RUNTIME_VERSION or not value.get("dataRoot") or Path(value["dataRoot"]).resolve() != data_root():
        raise RuntimeError("端口上的工作台版本或数据目录不匹配，请先停止旧服务，或指定另一端口和数据目录")
    return True


def runtime_command(*arguments: str) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, *arguments]
    return [sys.executable, str(Path(__file__).resolve()), *arguments]


def discover_backend(allow_version_mismatch: bool = False) -> bool:
    """Accept only the live instance recorded under this user's data directory."""
    try:
        record = json.loads((data_root() / ".runtime.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return False
    if not isinstance(record, dict):
        return False
    port = record.get("port")
    instance = record.get("instanceId")
    if type(port) is not int or not 1 <= port <= 65535 or not instance:
        return False
    url = f"http://127.0.0.1:{port}"
    try:
        info = service_health(url)
    except RuntimeError:
        return False
    if not info or info.get("instanceId") != instance or info.get("dataRoot") != str(data_root()):
        return False
    if info.get("runtimeVersion") != RUNTIME_VERSION and not allow_version_mismatch:
        raise RuntimeError("请先从旧版工作台菜单停止后台服务并退出，再打开新版")
    os.environ["TEST_CASE_WORKBENCH_URL"] = url
    return True


def ensure_backend() -> subprocess.Popen[bytes] | None:
    automatic = not os.environ.get("TEST_CASE_WORKBENCH_URL")
    ready = discover_backend if automatic else service_available
    if ready():
        return None
    host, port = service_address()
    log_directory = data_root().parent / "logs"
    log_directory.mkdir(parents=True, exist_ok=True)
    log = (log_directory / "backend.log").open("ab")
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    process = subprocess.Popen(
        runtime_command("serve", "--host", host, "--port", str(port), *(["--auto-port"] if automatic else [])),
        stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=flags,
        start_new_session=sys.platform != "win32",
    )
    log.close()
    deadline = time.monotonic() + 30
    try:
        while time.monotonic() < deadline:
            if ready():
                return process
            if process.poll() is not None:
                # A concurrent launcher may have acquired the same data lock.
                if automatic and process.returncode == 75:
                    time.sleep(0.2)
                    continue
                time.sleep(0.5)
                if ready():
                    return None
                break
            time.sleep(0.2)
    except BaseException:
        stop_backend(process)
        raise
    stop_backend(process)
    raise RuntimeError(f"无法在 30 秒内启动 {service_url()}，请检查 {log_directory / 'backend.log'}")


def stop_backend(process: subprocess.Popen[bytes] | None) -> None:
    if process is None:
        return
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def run_client(script_name: str, arguments: list[str]) -> int:
    if script_name == "workbench_cli.py":
        parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
        parser.add_argument("--url")
        options, _ = parser.parse_known_args(arguments)
        if options.url:
            os.environ["TEST_CASE_WORKBENCH_URL"] = options.url
        if "--help" in arguments or "-h" in arguments:
            return run_python_script(bundled_path("scripts", script_name), arguments)
    ensure_backend()
    # The service owns asynchronous jobs, not the short-lived CLI/MCP client.
    return run_python_script(bundled_path("scripts", script_name), arguments)


@contextmanager
def storage_lock():
    root = data_root()
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".runtime.lock").open("a+b") as lock:
        lock.seek(0)
        if sys.platform == "win32":
            import msvcrt
            if os.fstat(lock.fileno()).st_size == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise StorageBusy("数据目录已被其他后台服务使用") from exc
        else:
            import fcntl
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise StorageBusy("数据目录已被其他后台服务使用") from exc
        yield


class StorageBusy(RuntimeError):
    pass


def request_stop() -> int:
    if not os.environ.get("TEST_CASE_WORKBENCH_URL") and not discover_backend(allow_version_mismatch=True):
        return 0
    value = service_health()
    if value is None:
        return 0
    # Permit stopping an older version with the same management protocol.
    if not value.get("dataRoot") or Path(value["dataRoot"]).resolve() != data_root():
        raise RuntimeError("不能停止其他数据目录的后台服务")
    metadata = json.loads((data_root() / ".runtime.json").read_text(encoding="utf-8"))
    if metadata["instanceId"] != value.get("instanceId"):
        raise RuntimeError("后台实例已变化，拒绝停止")
    request = urllib.request.Request(f"{service_url()}/api/runtime/stop", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json", "X-Workbench-Token": metadata["token"]})
    try:
        with urllib.request.urlopen(request, timeout=5):
            pass
    except urllib.error.HTTPError as exc:
        raise RuntimeError(exc.read().decode("utf-8")) from exc
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if service_health() is None:
            return 0
        time.sleep(0.2)
    raise RuntimeError("后台仍在优雅退出，请稍后重试")


def serve(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="workbench-runtime serve")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--auto-port", action="store_true")
    options = parser.parse_args(arguments)
    if options.host not in {"127.0.0.1", "localhost"}:
        raise RuntimeError("内置后台只允许监听本机 loopback 地址")
    with storage_lock(), socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # Bind before initializing the database; an occupied port must not reset jobs.
        ports = [options.port]
        if options.auto_port:
            try:
                previous = int((data_root() / ".runtime-port").read_text(encoding="ascii"))
                if 1 <= previous <= 65535:
                    ports.insert(0, previous)
            except (FileNotFoundError, ValueError):
                pass
            ports.extend([8766, 0])
        for port in dict.fromkeys(ports):
            try:
                listener.bind(("127.0.0.1", port))
                break
            except OSError as exc:
                if not options.auto_port or port == 0 or exc.errno not in {errno.EADDRINUSE, errno.EACCES}:
                    raise
        bound_port = listener.getsockname()[1]
        import uvicorn
        from app.main import app as application

        server = uvicorn.Server(uvicorn.Config(application, log_level="info"))
        application.state.instance_id = secrets.token_hex(16)
        application.state.management_token = secrets.token_urlsafe(32)
        application.state.request_shutdown = lambda: setattr(server, "should_exit", True)
        descriptor, temporary = tempfile.mkstemp(prefix=".runtime-", dir=data_root())
        metadata_path = data_root() / ".runtime.json"
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump({"instanceId": application.state.instance_id, "port": bound_port,
                           "token": application.state.management_token}, handle)
            os.replace(temporary, metadata_path)
            if options.auto_port:
                (data_root() / ".runtime-port").write_text(str(bound_port), encoding="ascii")
            server.run(sockets=[listener])
        finally:
            metadata_path.unlink(missing_ok=True)
            Path(temporary).unlink(missing_ok=True)
    return 0


def main() -> int:
    multiprocessing.freeze_support()
    configure_utf8_stdio()
    source_data_root = Path(__file__).resolve().parents[1] / "data"
    data_root = default_data_root() if getattr(sys, "frozen", False) else source_data_root
    os.environ.setdefault("WORKBENCH_DATA_ROOT", str(data_root))
    arguments = sys.argv[1:]
    if arguments and arguments[0].endswith(".py"):
        return run_python_script(Path(arguments[0]), arguments[1:])
    command = arguments.pop(0) if arguments else "serve"
    if command == "serve":
        return serve(arguments)
    if command == "start":
        ensure_backend()
        print(service_url())
        return 0
    if command == "stop":
        return request_stop()
    if command == "cli":
        return run_client("workbench_cli.py", arguments)
    if command == "mcp":
        return run_client("workbench_mcp.py", arguments)
    print(f"Unsupported runtime command: {command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except StorageBusy as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(75)
    except (OSError, RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
