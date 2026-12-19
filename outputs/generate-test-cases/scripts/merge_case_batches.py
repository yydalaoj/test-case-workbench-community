#!/usr/bin/env python3
"""Merge canonical test-case batches deterministically and reject conflicts."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "1.0"
METADATA_KEYS = ("schemaVersion", "requirement", "generation")


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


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
                sort_keys=False,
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
                sort_keys=False,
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


def validate_batch_shape(payload: Any, path: Path) -> list[str]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return [f"{path}: batch must be a JSON object"]
    required = {*METADATA_KEYS, "testCases"}
    missing = sorted(required - set(payload))
    extra = sorted(set(payload) - required)
    if missing:
        errors.append(f"{path}: missing top-level fields: {', '.join(missing)}")
    if extra:
        errors.append(f"{path}: unsupported top-level fields: {', '.join(extra)}")
    if payload.get("schemaVersion") != SCHEMA_VERSION:
        errors.append(f"{path}: schemaVersion must be '1.0'")
    cases = payload.get("testCases")
    if not isinstance(cases, list):
        errors.append(f"{path}: testCases must be an array")
    elif not cases:
        errors.append(f"{path}: testCases must not be empty")
    else:
        for index, case in enumerate(cases):
            if not isinstance(case, dict):
                errors.append(f"{path}: testCases[{index}] must be an object")
            elif not isinstance(case.get("id"), str) or not case["id"].strip():
                errors.append(f"{path}: testCases[{index}].id must be a non-empty string")
    return errors


def validate_canonical_batch(payload: Any, path: Path) -> list[str]:
    validator_path = Path(__file__).with_name("validate_cases.py")
    spec = importlib.util.spec_from_file_location("_canonical_validate_cases", validator_path)
    if spec is None or spec.loader is None:
        return [f"{path}: cannot load canonical validator: {validator_path}"]
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    collector, _summary = module.validate(payload, None)
    return [
        f"{path}:{item['code']}:{item['path']}: {item['message']}"
        for item in collector.errors
    ]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Merge case-batch JSON files in command-line order. Metadata must be identical, "
            "case IDs must be unique, and existing output is never overwritten without --force."
        )
    )
    parser.add_argument("output", help="Merged JSON output path")
    parser.add_argument("batches", nargs="+", help="Batch JSON files in desired stable order")
    parser.add_argument(
        "--force", action="store_true", help="Replace an existing regular output file atomically"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    raw_output_path = Path(args.output).expanduser().absolute()
    output_path = raw_output_path.resolve()
    batch_paths = [Path(raw).expanduser().resolve() for raw in args.batches]
    errors: list[str] = []
    try:
        if len(batch_paths) != len(set(batch_paths)):
            errors.append("the same batch path was provided more than once")
        if output_path in batch_paths:
            errors.append("output path cannot also be an input batch")
        if any(candidate.is_symlink() for candidate in (raw_output_path, *raw_output_path.parents)):
            errors.append(f"output path contains a symlink component: {raw_output_path}")
        if output_path.exists() and not args.force:
            errors.append(f"output already exists; pass --force to replace it: {output_path}")
        if output_path.exists() and not output_path.is_file():
            errors.append(f"output exists and is not a regular file: {output_path}")

        loaded: list[tuple[Path, dict[str, Any]]] = []
        for path in batch_paths:
            try:
                payload = load_json(path)
                shape_errors = validate_batch_shape(payload, path)
                errors.extend(shape_errors)
                if isinstance(payload, dict):
                    errors.extend(validate_canonical_batch(payload, path))
                    loaded.append((path, payload))
            except (OSError, ValueError, json.JSONDecodeError) as error:
                errors.append(f"{path}: {error}")

        if loaded:
            canonical_path, canonical = loaded[0]
            for path, payload in loaded[1:]:
                for key in METADATA_KEYS:
                    if payload.get(key) != canonical.get(key):
                        errors.append(
                            f"{path}: metadata field {key!r} conflicts with {canonical_path}"
                        )

        merged_cases: list[dict[str, Any]] = []
        seen: dict[str, tuple[Path, int]] = {}
        for path, payload in loaded:
            cases = payload.get("testCases")
            if not isinstance(cases, list):
                continue
            for index, case in enumerate(cases):
                if not isinstance(case, dict):
                    continue
                case_id = case.get("id")
                if not isinstance(case_id, str) or not case_id.strip():
                    continue
                if case_id in seen:
                    first_path, first_index = seen[case_id]
                    if case == merged_cases[first_index]:
                        errors.append(
                            f"duplicate case ID {case_id!r} in {path}; already present in "
                            f"{first_path}; duplicates are rejected even when identical"
                        )
                    else:
                        errors.append(
                            f"conflicting case ID {case_id!r} in {path}; already present in "
                            f"{first_path} with different content"
                        )
                else:
                    seen[case_id] = (path, len(merged_cases))
                    merged_cases.append(case)

        if errors:
            emit(
                {
                    "schemaVersion": SCHEMA_VERSION,
                    "ok": False,
                    "output": str(output_path),
                    "batchCount": len(batch_paths),
                    "caseCount": len(merged_cases),
                    "errors": errors,
                }
            )
            return 1
        canonical = loaded[0][1]
        result = {key: canonical[key] for key in METADATA_KEYS}
        result["testCases"] = merged_cases
        if args.force:
            atomic_write_json(output_path, result)
        else:
            exclusive_write_json(output_path, result)
        emit(
            {
                "schemaVersion": SCHEMA_VERSION,
                "ok": True,
                "output": str(output_path),
                "batchCount": len(batch_paths),
                "caseCount": len(merged_cases),
                "caseIds": [case["id"] for case in merged_cases],
                "errors": [],
            }
        )
        return 0
    except (OSError, ValueError) as error:
        emit(
            {
                "schemaVersion": SCHEMA_VERSION,
                "ok": False,
                "output": str(output_path),
                "batchCount": len(batch_paths),
                "caseCount": 0,
                "errors": [str(error)],
            }
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
