#!/usr/bin/env python3
"""Create a recoverable run directory and its initial session state."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "1.0"
STATE_NAME = ".session_state.json"
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
RUN_DIRECTORIES = (
    "context",
    "analysis",
    "design",
    "batches",
    "output",
    "review",
    "reports",
    "logs",
)
TASK_KEYS = {"task0", "task1", "task2", "task3", "task4"}
TASK_STATUS_VALUES = {
    "pending",
    "running",
    "completed",
    "skipped",
    "awaiting_user",
    "approved",
    "failed",
}
REQUIRED_STATE_KEYS = {
    "schemaVersion",
    "runId",
    "stage",
    "createdAt",
    "updatedAt",
    "inputManifest",
    "taskStatus",
    "skipReasons",
    "clarifications",
    "rulesRead",
    "artifacts",
    "modelConfig",
    "validation",
    "review",
    "checkpoints",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def generated_run_id() -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"run-{timestamp}-{uuid.uuid4().hex[:8]}"


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(
                payload,
                handle,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def exclusive_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Create a JSON file atomically and fail if another process won the race."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(
                payload,
                handle,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary_name, path)
    except Exception:
        raise
    finally:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass


def safe_run_directory(raw_path: str) -> Path:
    raw = Path(raw_path).expanduser().absolute()
    if any(candidate.is_symlink() for candidate in (raw, *raw.parents)):
        raise ValueError(f"run directory path contains a symlink component: {raw}")
    path = raw.resolve()
    forbidden = {Path(path.anchor).resolve(), Path.home().resolve()}
    if path in forbidden:
        raise ValueError(f"refusing unsafe run directory: {path}")
    return path


def reject_non_finite(value: str) -> None:
    raise ValueError(f"non-finite JSON number is not allowed: {value}")


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key is not allowed: {key!r}")
        result[key] = value
    return result


def initial_state(run_id: str) -> dict[str, Any]:
    created_at = utc_now()
    return {
        "schemaVersion": SCHEMA_VERSION,
        "runId": run_id,
        "stage": "initialized",
        "createdAt": created_at,
        "updatedAt": created_at,
        "inputManifest": "context/manifest.json",
        "taskStatus": {
            "task0": "running",
            "task1": "pending",
            "task2": "pending",
            "task3": "pending",
            "task4": "pending",
        },
        "skipReasons": {},
        "clarifications": [],
        "rulesRead": [],
        "artifacts": {"sessionState": STATE_NAME},
        "modelConfig": {},
        "validation": {},
        "review": {},
        "checkpoints": [
            {
                "stage": "initialized",
                "timestamp": created_at,
                "artifact": STATE_NAME,
            }
        ],
    }


def validate_existing_state(payload: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["session state must be a JSON object"]
    if payload.get("schemaVersion") != SCHEMA_VERSION:
        errors.append("session state schemaVersion must be '1.0'")
    missing = sorted(REQUIRED_STATE_KEYS - set(payload))
    if missing:
        errors.append("session state missing fields: " + ", ".join(missing))
    run_id = payload.get("runId")
    if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id):
        errors.append("session state runId is missing or unsafe")
    if not is_non_empty_string(payload.get("stage")):
        errors.append("session state stage must be a non-empty string")
    if payload.get("inputManifest") != "context/manifest.json":
        errors.append("session state inputManifest must be 'context/manifest.json'")
    if not isinstance(payload.get("taskStatus"), dict):
        errors.append("session state taskStatus must be an object")
    else:
        task_status = payload["taskStatus"]
        missing_tasks = sorted(TASK_KEYS - set(task_status))
        extra_tasks = sorted(set(task_status) - TASK_KEYS)
        if missing_tasks:
            errors.append("session state taskStatus missing tasks: " + ", ".join(missing_tasks))
        if extra_tasks:
            errors.append("session state taskStatus has unsupported tasks: " + ", ".join(extra_tasks))
        for task, status in task_status.items():
            if not isinstance(status, str) or status not in TASK_STATUS_VALUES:
                errors.append(
                    f"session state {task} status must be one of {sorted(TASK_STATUS_VALUES)}"
                )
    for name in ("createdAt", "updatedAt"):
        if not is_non_empty_string(payload.get(name)):
            errors.append(f"session state {name} must be a non-empty string")
    for name in ("clarifications", "rulesRead", "checkpoints"):
        if not isinstance(payload.get(name), list):
            errors.append(f"session state {name} must be an array")
    for name in (
        "skipReasons",
        "artifacts",
        "modelConfig",
        "validation",
        "review",
    ):
        if not isinstance(payload.get(name), dict):
            errors.append(f"session state {name} must be an object")
    return errors


def is_non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Initialize a generate-test-cases run directory without overwriting state."
    )
    parser.add_argument("run_directory", help="New or existing run directory")
    parser.add_argument("--run-id", help="Stable run ID; generated when omitted")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Verify and reuse an existing state instead of creating one",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        run_directory = safe_run_directory(args.run_directory)
        if args.run_id and not RUN_ID_RE.fullmatch(args.run_id):
            raise ValueError(
                "run ID must start with an alphanumeric character and contain only "
                "letters, digits, dot, underscore, or hyphen (maximum 128 characters)"
            )
        state_path = run_directory / STATE_NAME
        if state_path.is_symlink():
            raise ValueError(f"refusing symlinked session state: {state_path}")

        if args.resume:
            if not state_path.is_file():
                raise ValueError(f"cannot resume: state does not exist: {state_path}")
            with state_path.open("r", encoding="utf-8") as handle:
                state = json.load(
                    handle,
                    parse_constant=reject_non_finite,
                    object_pairs_hook=reject_duplicate_keys,
                )
            errors = validate_existing_state(state)
            if errors:
                emit(
                    {
                        "schemaVersion": SCHEMA_VERSION,
                        "ok": False,
                        "action": "resume",
                        "runDirectory": str(run_directory),
                        "errors": errors,
                    }
                )
                return 1
            if args.run_id and state["runId"] != args.run_id:
                raise ValueError(
                    f"run ID mismatch: state has {state['runId']!r}, "
                    f"argument has {args.run_id!r}"
                )
            for relative_directory in RUN_DIRECTORIES:
                directory = run_directory / relative_directory
                if directory.is_symlink():
                    raise ValueError(f"refusing symlinked run directory component: {directory}")
                directory.mkdir(parents=True, exist_ok=True)
            emit(
                {
                    "schemaVersion": SCHEMA_VERSION,
                    "ok": True,
                    "action": "resume",
                    "runId": state["runId"],
                    "runDirectory": str(run_directory),
                    "statePath": str(state_path),
                }
            )
            return 0

        if state_path.exists() or state_path.is_symlink():
            raise ValueError(
                f"session state already exists; use --resume instead: {state_path}"
            )
        run_directory.mkdir(parents=True, exist_ok=True)
        for relative_directory in RUN_DIRECTORIES:
            directory = run_directory / relative_directory
            if directory.is_symlink():
                raise ValueError(f"refusing symlinked run directory component: {directory}")
            if directory.exists() and not directory.is_dir():
                raise ValueError(f"required directory path is not a directory: {directory}")
            directory.mkdir(parents=True, exist_ok=True)
        state = initial_state(args.run_id or generated_run_id())
        exclusive_write_json(state_path, state)
        emit(
            {
                "schemaVersion": SCHEMA_VERSION,
                "ok": True,
                "action": "initialize",
                "runId": state["runId"],
                "runDirectory": str(run_directory),
                "statePath": str(state_path),
                "directories": list(RUN_DIRECTORIES),
            }
        )
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as error:
        emit(
            {
                "schemaVersion": SCHEMA_VERSION,
                "ok": False,
                "action": "resume" if args.resume else "initialize",
                "errors": [str(error)],
            }
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
