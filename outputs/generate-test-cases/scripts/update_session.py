#!/usr/bin/env python3
"""Atomically update a generate-test-cases session state.

The command deliberately exposes a small set of typed mutations instead of a
generic JSON patch so callers cannot silently corrupt the recovery contract.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from init_session import (
    STATE_NAME,
    TASK_KEYS,
    TASK_STATUS_VALUES,
    reject_duplicate_keys,
    reject_non_finite,
    safe_run_directory,
    validate_existing_state,
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def load_state(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(
            handle,
            parse_constant=reject_non_finite,
            object_pairs_hook=reject_duplicate_keys,
        )
    errors = validate_existing_state(payload)
    if errors:
        raise ValueError("invalid session state: " + "; ".join(errors))
    return payload


def atomic_write(path: Path, payload: dict[str, Any]) -> None:
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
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


def parse_pair(raw: str, label: str) -> tuple[str, str]:
    if "=" not in raw:
        raise ValueError(f"{label} must use KEY=VALUE")
    key, value = raw.split("=", 1)
    if not key.strip() or not value.strip():
        raise ValueError(f"{label} requires non-empty KEY and VALUE")
    return key.strip(), value.strip()


def safe_relative_artifact(run_directory: Path, raw: str) -> tuple[str, Path]:
    candidate = Path(raw)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"artifact path must be relative to the run directory: {raw}")
    resolved = (run_directory / candidate).resolve()
    if run_directory not in resolved.parents:
        raise ValueError(f"artifact escapes the run directory: {raw}")
    if not resolved.is_file() or resolved.is_symlink():
        raise ValueError(f"artifact must be an existing regular file: {raw}")
    return candidate.as_posix(), resolved


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Atomically update a test-case run state.")
    parser.add_argument("run_directory")
    parser.add_argument("--stage", help="Set the current workflow stage")
    parser.add_argument("--task", action="append", default=[], help="TASK=STATUS")
    parser.add_argument("--artifact", action="append", default=[], help="NAME=RELATIVE_PATH")
    parser.add_argument("--validation", action="append", default=[], help="NAME=RELATIVE_PATH")
    parser.add_argument("--review", action="append", default=[], help="NAME=RELATIVE_PATH")
    parser.add_argument("--skip-reason", action="append", default=[], help="TASK=REASON")
    parser.add_argument("--approve-design", help="Relative path to the immutable design file")
    parser.add_argument("--decision", default="Approved by user")
    parser.add_argument("--actor", default="user")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        run_directory = safe_run_directory(args.run_directory)
        state_path = run_directory / STATE_NAME
        if not state_path.is_file() or state_path.is_symlink():
            raise ValueError(f"session state does not exist or is unsafe: {state_path}")
        state = load_state(state_path)
        changed: list[str] = []

        if args.stage:
            state["stage"] = args.stage.strip()
            changed.append("stage")

        for raw in args.task:
            task, status = parse_pair(raw, "--task")
            if task not in TASK_KEYS:
                raise ValueError(f"unsupported task: {task}")
            if status not in TASK_STATUS_VALUES:
                raise ValueError(f"unsupported task status: {status}")
            state["taskStatus"][task] = status
            changed.append(f"taskStatus.{task}")

        for option, target_name in (
            (args.artifact, "artifacts"),
            (args.validation, "validation"),
            (args.review, "review"),
        ):
            for raw in option:
                key, value = parse_pair(raw, f"--{target_name}")
                relative, _ = safe_relative_artifact(run_directory, value)
                state[target_name][key] = relative
                changed.append(f"{target_name}.{key}")

        for raw in args.skip_reason:
            task, reason = parse_pair(raw, "--skip-reason")
            if task not in TASK_KEYS:
                raise ValueError(f"unsupported task: {task}")
            state["skipReasons"][task] = reason
            changed.append(f"skipReasons.{task}")

        if args.approve_design:
            relative, design_path = safe_relative_artifact(run_directory, args.approve_design)
            design_hash = sha256_file(design_path)
            state["review"]["designApproval"] = {
                "status": "approved",
                "designPath": relative,
                "designSha256": design_hash,
                "actor": args.actor,
                "decision": args.decision,
                "timestamp": utc_now(),
            }
            state["taskStatus"]["task3"] = "approved"
            state["stage"] = "design-approved"
            changed.extend(["review.designApproval", "taskStatus.task3", "stage"])

        if not changed:
            raise ValueError("no update was requested")

        timestamp = utc_now()
        state["updatedAt"] = timestamp
        state["checkpoints"].append(
            {"stage": state["stage"], "timestamp": timestamp, "changes": sorted(set(changed))}
        )
        errors = validate_existing_state(state)
        if errors:
            raise ValueError("updated state is invalid: " + "; ".join(errors))
        atomic_write(state_path, state)
        print(json.dumps({
            "schemaVersion": "1.0",
            "ok": True,
            "runId": state["runId"],
            "stage": state["stage"],
            "changed": sorted(set(changed)),
            "statePath": str(state_path),
        }, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"schemaVersion": "1.0", "ok": False, "errors": [str(exc)]}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
