#!/usr/bin/env python3
"""Compare two canonical test-case bundles and audit stable-ID lineage."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "1.0"


def reject_non_finite(value: str) -> None:
    raise ValueError(f"non-finite JSON number is not allowed: {value}")


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key is not allowed: {key!r}")
        result[key] = value
    return result


def load_json_snapshot(path: Path) -> tuple[Any, bytes]:
    raw = path.read_bytes()
    return (
        json.loads(
            raw.decode("utf-8"),
            parse_constant=reject_non_finite,
            object_pairs_hook=reject_duplicate_keys,
        ),
        raw,
    )


def canonical_validator() -> Any:
    validator_path = Path(__file__).with_name("validate_cases.py")
    spec = importlib.util.spec_from_file_location("_canonical_validate_cases", validator_path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load canonical validator: {validator_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_bundle(payload: Any, label: str, validator: Any) -> list[str]:
    collector, _summary = validator.validate(payload, None)
    return [
        f"{label}:{item['code']}:{item['path']}: {item['message']}"
        for item in collector.errors
    ]


def cases_by_id(payload: Any) -> dict[str, dict[str, Any]]:
    cases = payload.get("testCases") if isinstance(payload, dict) else None
    if not isinstance(cases, list):
        return {}
    return {
        case["id"]: case
        for case in cases
        if isinstance(case, dict) and isinstance(case.get("id"), str)
    }


def case_without_id(case: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in case.items() if key != "id"}


def changed_fields(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    keys = sorted((set(before) | set(after)) - {"id"})
    return [key for key in keys if before.get(key) != after.get(key)]


def atomic_write_text(path: Path, text: str) -> None:
    raw_path = path.expanduser().absolute()
    if any(candidate.is_symlink() for candidate in (raw_path, *raw_path.parents)):
        raise ValueError(f"refusing report path with a symlink component: {raw_path}")
    resolved = raw_path.resolve()
    if resolved.exists():
        raise ValueError(f"refusing to overwrite existing report: {resolved}")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{resolved.name}.", suffix=".tmp", dir=str(resolved.parent)
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temporary_name, resolved)
    finally:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass


def build_report(
    baseline: Any,
    current: Any,
    *,
    baseline_path: Path,
    current_path: Path,
    baseline_bytes: bytes,
    current_bytes: bytes,
) -> dict[str, Any]:
    validator = canonical_validator()
    errors = validate_bundle(baseline, "baseline", validator) + validate_bundle(
        current, "current", validator
    )
    baseline_cases = cases_by_id(baseline)
    current_cases = cases_by_id(current)
    baseline_ids = set(baseline_cases)
    current_ids = set(current_cases)

    unchanged: list[str] = []
    modified: list[dict[str, Any]] = []
    suspicious_reuse: list[dict[str, Any]] = []
    for case_id in sorted(baseline_ids & current_ids):
        before = baseline_cases[case_id]
        after = current_cases[case_id]
        fields = changed_fields(before, after)
        if fields:
            item = {"caseId": case_id, "changedFields": fields}
            modified.append(item)
            if before.get("testPointId") != after.get("testPointId"):
                suspicious_reuse.append(
                    {
                        **item,
                        "baselineTestPointId": before.get("testPointId"),
                        "currentTestPointId": after.get("testPointId"),
                        "reason": "stable ID moved to a different test point",
                    }
                )
        else:
            unchanged.append(case_id)

    baseline_fingerprints: dict[str, list[str]] = {}
    current_fingerprints: dict[str, list[str]] = {}
    for case_id, case in baseline_cases.items():
        baseline_fingerprints.setdefault(validator.scenario_fingerprint(case), []).append(case_id)
    for case_id, case in current_cases.items():
        current_fingerprints.setdefault(validator.scenario_fingerprint(case), []).append(case_id)

    duplicate_groups = [
        {"fingerprint": fingerprint, "caseIds": sorted(case_ids)}
        for fingerprint, case_ids in sorted(current_fingerprints.items())
        if len(case_ids) > 1
    ]
    renumbered: list[dict[str, Any]] = []
    for fingerprint in sorted(set(baseline_fingerprints) & set(current_fingerprints)):
        old_ids = sorted(baseline_fingerprints[fingerprint])
        new_ids = sorted(current_fingerprints[fingerprint])
        if old_ids != new_ids:
            renumbered.append(
                {
                    "fingerprint": fingerprint,
                    "baselineCaseIds": old_ids,
                    "currentCaseIds": new_ids,
                }
            )

    lineage_ok = not errors and not suspicious_reuse and not duplicate_groups and not renumbered
    return {
        "schemaVersion": SCHEMA_VERSION,
        "ok": lineage_ok,
        "baseline": str(baseline_path),
        "current": str(current_path),
        "baselineSha256": hashlib.sha256(baseline_bytes).hexdigest(),
        "currentSha256": hashlib.sha256(current_bytes).hexdigest(),
        "summary": {
            "baselineCaseCount": len(baseline_cases),
            "currentCaseCount": len(current_cases),
            "unchangedCount": len(unchanged),
            "modifiedCount": len(modified),
            "addedCount": len(current_ids - baseline_ids),
            "retiredCount": len(baseline_ids - current_ids),
            "renumberedScenarioCount": len(renumbered),
            "suspiciousIdReuseCount": len(suspicious_reuse),
            "duplicateScenarioGroupCount": len(duplicate_groups),
        },
        "lineage": {
            "unchangedCaseIds": unchanged,
            "modified": modified,
            "addedCaseIds": sorted(current_ids - baseline_ids),
            "retiredCaseIds": sorted(baseline_ids - current_ids),
            "renumberedScenarios": renumbered,
            "suspiciousIdReuse": suspicious_reuse,
            "duplicateScenarioGroups": duplicate_groups,
        },
        "errors": errors,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compare baseline and current canonical test-case JSON, report added/retired/"
            "modified cases, and fail on ID renumbering, cross-test-point ID reuse, or "
            "duplicate executable scenarios."
        )
    )
    parser.add_argument("baseline", help="Previously approved canonical JSON")
    parser.add_argument("current", help="Candidate canonical JSON")
    parser.add_argument("--output", help="Optional JSON report output path")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        baseline_path = Path(args.baseline).expanduser().resolve(strict=True)
        current_path = Path(args.current).expanduser().resolve(strict=True)
        if baseline_path == current_path:
            raise ValueError("baseline and current must be different files")
        baseline, baseline_bytes = load_json_snapshot(baseline_path)
        current, current_bytes = load_json_snapshot(current_path)
        report = build_report(
            baseline,
            current,
            baseline_path=baseline_path,
            current_path=current_path,
            baseline_bytes=baseline_bytes,
            current_bytes=current_bytes,
        )
        serialized = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.output:
            output_path = Path(args.output).expanduser().resolve()
            if output_path in {baseline_path, current_path}:
                raise ValueError("report output must not overwrite a source input")
            atomic_write_text(output_path, serialized)
        sys.stdout.write(serialized)
        if report["errors"]:
            return 1
        return 0 if report["ok"] else 2
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as error:
        print(
            json.dumps(
                {"schemaVersion": SCHEMA_VERSION, "ok": False, "errors": [str(error)]},
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
