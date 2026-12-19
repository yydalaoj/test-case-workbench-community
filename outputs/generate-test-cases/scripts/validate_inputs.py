#!/usr/bin/env python3
"""Create or verify an immutable SHA-256 input manifest for one run."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "1.0"
BUFFER_SIZE = 1024 * 1024
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def snapshot_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    byte_count = 0
    with path.open("rb") as handle:
        before = os.fstat(handle.fileno())
        while block := handle.read(BUFFER_SIZE):
            digest.update(block)
            byte_count += len(block)
        after = os.fstat(handle.fileno())
    current = path.stat()
    identity_before = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
    identity_after = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
    if identity_before != identity_after or byte_count != after.st_size:
        raise ValueError(f"input changed while hashing: {path}")
    identity_current = (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns)
    if identity_after != identity_current:
        raise ValueError(f"input path changed while hashing: {path}")
    return byte_count, digest.hexdigest()


def relative_to_manifest(path: Path, manifest_path: Path) -> str:
    return Path(os.path.relpath(path, start=manifest_path.parent)).as_posix()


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


def ensure_regular_file(path: Path) -> Path:
    raw_path = path.expanduser().absolute()
    if raw_path.is_symlink():
        raise ValueError(f"input must not be a symlink: {raw_path}")
    resolved = raw_path.resolve(strict=True)
    if not resolved.is_file():
        raise ValueError(f"input must be a regular, non-symlink file: {path}")
    return resolved


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(
            handle,
            parse_constant=reject_non_finite,
            object_pairs_hook=reject_duplicate_keys,
        )


def reject_non_finite(value: str) -> None:
    raise ValueError(f"non-finite JSON number is not allowed: {value}")


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key is not allowed: {key!r}")
        result[key] = value
    return result


def create_manifest(manifest_path: Path, input_paths: list[str], run_id: str | None) -> int:
    if not input_paths:
        raise ValueError("at least one --input file is required when creating a manifest")
    if run_id is not None and not RUN_ID_RE.fullmatch(run_id):
        raise ValueError("run ID is invalid or unsafe")
    raw_manifest_path = manifest_path.expanduser().absolute()
    if any(
        candidate.is_symlink() for candidate in (raw_manifest_path, *raw_manifest_path.parents)
    ):
        raise ValueError(f"manifest path contains a symlink component: {raw_manifest_path}")
    manifest_path = raw_manifest_path.resolve()
    if manifest_path.exists():
        raise ValueError(f"refusing to overwrite existing manifest: {manifest_path}")

    entries: list[dict[str, Any]] = []
    seen_paths: set[Path] = set()
    for raw_path in input_paths:
        path = ensure_regular_file(Path(raw_path))
        if path == manifest_path:
            raise ValueError("manifest cannot include itself")
        if path in seen_paths:
            raise ValueError(f"duplicate input path: {path}")
        seen_paths.add(path)
        byte_count, digest = snapshot_file(path)
        entries.append(
            {
                "path": relative_to_manifest(path, manifest_path),
                "bytes": byte_count,
                "sha256": digest,
            }
        )
    entries.sort(key=lambda item: item["path"])
    payload: dict[str, Any] = {
        "schemaVersion": SCHEMA_VERSION,
        "createdAt": utc_now(),
        "algorithm": "sha256",
        "files": entries,
    }
    if run_id:
        payload["runId"] = run_id
    exclusive_write_json(manifest_path, payload)
    emit(
        {
            "schemaVersion": SCHEMA_VERSION,
            "ok": True,
            "mode": "create",
            "manifest": str(manifest_path),
            "fileCount": len(entries),
            "files": entries,
        }
    )
    return 0


def validate_manifest_shape(payload: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["manifest must be a JSON object"]
    required_keys = {"schemaVersion", "createdAt", "algorithm", "files"}
    allowed_keys = required_keys | {"runId"}
    missing_keys = sorted(required_keys - set(payload))
    extra_keys = sorted(set(payload) - allowed_keys)
    if missing_keys:
        errors.append("manifest missing fields: " + ", ".join(missing_keys))
    if extra_keys:
        errors.append("manifest has unsupported fields: " + ", ".join(extra_keys))
    if payload.get("schemaVersion") != SCHEMA_VERSION:
        errors.append("manifest schemaVersion must be '1.0'")
    if payload.get("algorithm") != "sha256":
        errors.append("manifest algorithm must be 'sha256'")
    if not isinstance(payload.get("createdAt"), str) or not payload["createdAt"].strip():
        errors.append("manifest createdAt must be a non-empty string")
    if "runId" in payload and (
        not isinstance(payload["runId"], str) or not RUN_ID_RE.fullmatch(payload["runId"])
    ):
        errors.append("manifest runId is invalid or unsafe")
    files = payload.get("files")
    if not isinstance(files, list) or not files:
        errors.append("manifest files must be a non-empty array")
        return errors
    expected_keys = {"path", "bytes", "sha256"}
    seen_paths: set[str] = set()
    for index, entry in enumerate(files):
        location = f"files[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{location} must be an object")
            continue
        extra = sorted(set(entry) - expected_keys)
        missing = sorted(expected_keys - set(entry))
        if missing:
            errors.append(f"{location} missing fields: {', '.join(missing)}")
        if extra:
            errors.append(f"{location} has unsupported fields: {', '.join(extra)}")
        raw_path = entry.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            errors.append(f"{location}.path must be a non-empty string")
        elif raw_path in seen_paths:
            errors.append(f"duplicate manifest path: {raw_path}")
        else:
            seen_paths.add(raw_path)
        raw_bytes = entry.get("bytes")
        if not isinstance(raw_bytes, int) or isinstance(raw_bytes, bool) or raw_bytes < 0:
            errors.append(f"{location}.bytes must be a non-negative integer")
        raw_hash = entry.get("sha256")
        if (
            not isinstance(raw_hash, str)
            or len(raw_hash) != 64
            or any(character not in "0123456789abcdef" for character in raw_hash)
        ):
            errors.append(f"{location}.sha256 must be a lowercase SHA-256 hex digest")
    return errors


def verify_manifest(manifest_path: Path, expected_run_id: str | None) -> int:
    raw_manifest_path = manifest_path.expanduser().absolute()
    if any(
        candidate.is_symlink() for candidate in (raw_manifest_path, *raw_manifest_path.parents)
    ):
        raise ValueError(f"manifest path contains a symlink component: {raw_manifest_path}")
    manifest_path = raw_manifest_path.resolve(strict=True)
    if expected_run_id is not None and not RUN_ID_RE.fullmatch(expected_run_id):
        raise ValueError("expected run ID is invalid or unsafe")
    if not manifest_path.is_file():
        raise ValueError(f"manifest is not a regular file: {manifest_path}")
    payload = load_json(manifest_path)
    errors = validate_manifest_shape(payload)
    if expected_run_id and isinstance(payload, dict) and payload.get("runId") != expected_run_id:
        errors.append(
            f"runId mismatch: expected {expected_run_id!r}, got {payload.get('runId')!r}"
        )
    checks: list[dict[str, Any]] = []
    if not errors:
        for entry in payload["files"]:
            raw_path = Path(entry["path"])
            candidate = raw_path if raw_path.is_absolute() else manifest_path.parent / raw_path
            try:
                path = ensure_regular_file(candidate)
                actual_size, actual_hash = snapshot_file(path)
                entry_errors: list[str] = []
                if actual_size != entry["bytes"]:
                    entry_errors.append(
                        f"size mismatch: expected {entry['bytes']}, got {actual_size}"
                    )
                if actual_hash != entry["sha256"]:
                    entry_errors.append(
                        f"sha256 mismatch: expected {entry['sha256']}, got {actual_hash}"
                    )
                checks.append(
                    {
                        "path": entry["path"],
                        "ok": not entry_errors,
                        "errors": entry_errors,
                    }
                )
                errors.extend(f"{entry['path']}: {message}" for message in entry_errors)
            except (OSError, ValueError) as error:
                checks.append({"path": entry["path"], "ok": False, "errors": [str(error)]})
                errors.append(f"{entry['path']}: {error}")
    emit(
        {
            "schemaVersion": SCHEMA_VERSION,
            "ok": not errors,
            "mode": "verify",
            "manifest": str(manifest_path),
            "fileCount": (
                len(payload.get("files"))
                if isinstance(payload, dict) and isinstance(payload.get("files"), list)
                else 0
            ),
            "checks": checks,
            "errors": errors,
        }
    )
    return 0 if not errors else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Create or verify a versioned SHA-256 manifest for input files."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser("create", help="Create a new manifest")
    create.add_argument("manifest", help="Manifest JSON path (must not exist)")
    create.add_argument(
        "--input", action="append", default=[], help="Input file; repeat for multiple files"
    )
    create.add_argument("--run-id", help="Optional run ID to bind to this manifest")
    verify = subparsers.add_parser("verify", help="Verify every file in an existing manifest")
    verify.add_argument("manifest", help="Manifest JSON path")
    verify.add_argument("--run-id", help="Require this run ID")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "create":
            return create_manifest(Path(args.manifest), args.input, args.run_id)
        return verify_manifest(Path(args.manifest), args.run_id)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        emit(
            {
                "schemaVersion": SCHEMA_VERSION,
                "ok": False,
                "mode": args.command,
                "errors": [str(error)],
            }
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
