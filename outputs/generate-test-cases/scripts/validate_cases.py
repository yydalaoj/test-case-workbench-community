#!/usr/bin/env python3
"""Deterministically validate canonical test-case JSON and cross references."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "1.0"
PLACEHOLDER_RE = re.compile(r"(?<![A-Za-z0-9])(?:TODO|TBD)(?![A-Za-z0-9])", re.IGNORECASE)
CASE_ID_RE = re.compile(r"^TC-[0-9]{3,}$")
TEST_POINT_ID_RE = re.compile(r"^TP-[0-9]{3,}$")
REQUIREMENT_ID_RE = re.compile(r"^REQ-[A-Z0-9][A-Z0-9._-]*$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
PRIORITIES = {"P0", "P1", "P2", "P3"}
TOP_KEYS = {"schemaVersion", "requirement", "generation", "testCases"}
REQUIREMENT_KEYS = {"id", "title", "sourceRefs"}
GENERATION_KEYS = {"runId", "designVersion"}
CASE_KEYS = {
    "id",
    "testPointId",
    "title",
    "requirementRefs",
    "modulePath",
    "priority",
    "risk",
    "preconditions",
    "steps",
    "testData",
    "tags",
    "sourceRefs",
}
REQUIRED_CASE_KEYS = CASE_KEYS - {"sourceRefs"}
STEP_KEYS = {"action", "expected"}


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


class Collector:
    def __init__(self) -> None:
        self.errors: list[dict[str, Any]] = []
        self.warnings: list[dict[str, Any]] = []

    def error(self, code: str, path: str, message: str) -> None:
        self.errors.append({"code": code, "path": path, "message": message})

    def warning(self, code: str, path: str, message: str) -> None:
        self.warnings.append({"code": code, "path": path, "message": message})


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(
            handle,
            parse_constant=reject_non_finite,
            object_pairs_hook=reject_duplicate_keys,
        )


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


def reject_non_finite(value: str) -> None:
    raise ValueError(f"non-finite JSON number is not allowed: {value}")


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key is not allowed: {key!r}")
        result[key] = value
    return result


def atomic_write_text(path: Path, text: str) -> None:
    raw_path = path.expanduser().absolute()
    if any(candidate.is_symlink() for candidate in (raw_path, *raw_path.parents)):
        raise ValueError(f"refusing report path with a symlink component: {raw_path}")
    path = raw_path.resolve()
    if path.exists():
        raise ValueError(f"refusing to overwrite existing report: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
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


def is_non_empty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def check_string(
    value: Any,
    path: str,
    collector: Collector,
    *,
    pattern: re.Pattern[str] | None = None,
) -> bool:
    if not is_non_empty_string(value):
        collector.error("invalid_string", path, "must be a non-empty string")
        return False
    if PLACEHOLDER_RE.search(value):
        collector.error("placeholder", path, "contains a TODO/TBD placeholder")
    if pattern is not None and not pattern.fullmatch(value):
        collector.error("invalid_format", path, f"has invalid format: {value!r}")
        return False
    return True


def check_string_array(
    value: Any,
    path: str,
    collector: Collector,
    *,
    minimum: int,
    pattern: re.Pattern[str] | None = None,
) -> list[str]:
    if not isinstance(value, list):
        collector.error("invalid_type", path, "must be an array")
        return []
    if len(value) < minimum:
        collector.error("too_few_items", path, f"must contain at least {minimum} item(s)")
    valid_values: list[str] = []
    seen: set[str] = set()
    for index, item in enumerate(value):
        item_path = f"{path}[{index}]"
        if check_string(item, item_path, collector, pattern=pattern):
            valid_values.append(item)
            if item in seen:
                collector.error("duplicate_value", item_path, f"duplicate array value {item!r}")
            seen.add(item)
    return valid_values


def check_keys(
    value: Any,
    path: str,
    collector: Collector,
    *,
    required: set[str],
    allowed: set[str],
) -> bool:
    if not isinstance(value, dict):
        collector.error("invalid_type", path, "must be an object")
        return False
    for missing in sorted(required - set(value)):
        collector.error("missing_field", f"{path}.{missing}", "required field is missing")
    for extra in sorted(set(value) - allowed):
        collector.error("unsupported_field", f"{path}.{extra}", "field is not allowed")
    return True


def recursively_check_placeholders(value: Any, path: str, collector: Collector) -> None:
    if isinstance(value, str):
        if PLACEHOLDER_RE.search(value):
            collector.error("placeholder", path, "contains a TODO/TBD placeholder")
    elif isinstance(value, dict):
        for key, item in value.items():
            recursively_check_placeholders(item, f"{path}.{key}", collector)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            recursively_check_placeholders(item, f"{path}[{index}]", collector)


def normalize_for_fingerprint(value: Any) -> Any:
    """Normalize scenario content for exact cross-ID duplicate detection."""
    if isinstance(value, str):
        return " ".join(value.casefold().split())
    if isinstance(value, list):
        return [normalize_for_fingerprint(item) for item in value]
    if isinstance(value, dict):
        return {
            key: normalize_for_fingerprint(value[key])
            for key in sorted(value)
        }
    return value


def scenario_fingerprint(case: dict[str, Any]) -> str:
    """Hash executable scenario content while ignoring labels and trace metadata."""
    projection = {
        "title": case.get("title"),
        "modulePath": case.get("modulePath"),
        "preconditions": case.get("preconditions"),
        "steps": case.get("steps"),
        "testData": case.get("testData"),
    }
    canonical = json.dumps(
        normalize_for_fingerprint(projection),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def normalize_design(payload: Any, collector: Collector) -> tuple[set[str], set[str]]:
    design_ids: set[str] = set()
    requirement_ids: set[str] = set()
    if isinstance(payload, dict):
        if payload.get("schemaVersion") != SCHEMA_VERSION:
            collector.error(
                "invalid_design_report",
                "$.design.schemaVersion",
                "design report schemaVersion must equal '1.0'",
            )
        if payload.get("ok") is not True:
            collector.error(
                "invalid_design_report",
                "$.design.ok",
                "supplied design report must explicitly have ok=true",
            )
        points = payload.get("testPoints")
        if (
            not isinstance(payload.get("designSha256"), str)
            or not SHA256_RE.fullmatch(payload["designSha256"])
        ):
            collector.error(
                "invalid_design_digest",
                "$.design.designSha256",
                "must be a lowercase 64-character SHA-256 digest",
            )
    elif isinstance(payload, list):
        points = payload
        collector.error(
            "invalid_design_report",
            "$.design",
            "production validation requires the full validate_design.py report, not a bare array",
        )
    else:
        points = None
    if not isinstance(points, list):
        collector.error(
            "invalid_design",
            "$.design.testPoints",
            "design report must be an object with testPoints or a testPoints array",
        )
        return design_ids, requirement_ids
    for index, point in enumerate(points):
        path = f"$.design.testPoints[{index}]"
        if not isinstance(point, dict):
            collector.error("invalid_design", path, "must be an object")
            continue
        point_id = point.get("id") or point.get("testPointId")
        if check_string(point_id, f"{path}.id", collector, pattern=TEST_POINT_ID_RE):
            if point_id in design_ids:
                collector.error("duplicate_design_id", f"{path}.id", f"duplicate {point_id!r}")
            design_ids.add(point_id)
        refs = point.get("requirementRefs")
        for ref in check_string_array(
            refs,
            f"{path}.requirementRefs",
            collector,
            minimum=1,
            pattern=REQUIREMENT_ID_RE,
        ):
            requirement_ids.add(ref)
    return design_ids, requirement_ids


def verify_design_source_snapshot(
    design: Any, design_report_path: Path, collector: Collector
) -> None:
    if not isinstance(design, dict):
        return
    raw_source_path = design.get("design")
    declared_digest = design.get("designSha256")
    if not isinstance(raw_source_path, str) or not raw_source_path.strip():
        collector.error(
            "invalid_design_report",
            "$.design.design",
            "design report must name its source Markdown path",
        )
        return
    source_path = Path(raw_source_path)
    if not source_path.is_absolute():
        source_path = design_report_path.parent / source_path
    try:
        source_path = source_path.expanduser().resolve(strict=True)
        source_bytes = source_path.read_bytes()
        actual_digest = hashlib.sha256(source_bytes).hexdigest()
        if actual_digest != declared_digest:
            collector.error(
                "design_source_mismatch",
                "$.design.designSha256",
                f"declared digest does not match current source design {source_path}",
            )
            return
        validator_path = Path(__file__).with_name("validate_design.py")
        spec = importlib.util.spec_from_file_location("_validate_design_source", validator_path)
        if spec is None or spec.loader is None:
            raise ValueError(f"cannot load design validator: {validator_path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        parsed_points, problems = module.parse_design(source_bytes.decode("utf-8"))
        if problems:
            collector.error(
                "design_source_invalid",
                "$.design.testPoints",
                f"source design no longer validates ({len(problems)} problem(s))",
            )
        elif parsed_points != design.get("testPoints"):
            collector.error(
                "design_report_tampered",
                "$.design.testPoints",
                "reported testPoints do not match a fresh parse of the bound source design",
            )
    except (OSError, UnicodeDecodeError, ValueError) as error:
        collector.error(
            "design_source_unavailable", "$.design.design", f"cannot verify source design: {error}"
        )


def validate(payload: Any, design: Any | None, *, allow_empty: bool = False) -> tuple[Collector, dict[str, Any]]:
    collector = Collector()
    summary: dict[str, Any] = {
        "testCaseCount": 0,
        "uniqueTestCaseCount": 0,
        "referencedTestPointCount": 0,
        "referencedRequirementCount": 0,
        "stepCount": 0,
    }
    if not check_keys(payload, "$", collector, required=TOP_KEYS, allowed=TOP_KEYS):
        return collector, summary
    if payload.get("schemaVersion") != SCHEMA_VERSION:
        collector.error("invalid_version", "$.schemaVersion", "must equal '1.0'")

    requirement = payload.get("requirement")
    if check_keys(
        requirement,
        "$.requirement",
        collector,
        required={"id", "title"},
        allowed=REQUIREMENT_KEYS,
    ):
        check_string(requirement.get("id"), "$.requirement.id", collector)
        check_string(requirement.get("title"), "$.requirement.title", collector)
        if "sourceRefs" in requirement:
            check_string_array(
                requirement["sourceRefs"], "$.requirement.sourceRefs", collector, minimum=1
            )

    generation = payload.get("generation")
    if check_keys(
        generation,
        "$.generation",
        collector,
        required=GENERATION_KEYS,
        allowed=GENERATION_KEYS,
    ):
        check_string(
            generation.get("runId"), "$.generation.runId", collector, pattern=RUN_ID_RE
        )
        check_string(
            generation.get("designVersion"),
            "$.generation.designVersion",
            collector,
            pattern=SHA256_RE,
        )

    design_ids: set[str] = set()
    design_requirement_ids: set[str] = set()
    if design is not None:
        design_ids, design_requirement_ids = normalize_design(design, collector)
        approved_digest = design.get("designSha256") if isinstance(design, dict) else None
        if isinstance(approved_digest, str) and approved_digest:
            actual_design_version = (
                generation.get("designVersion") if isinstance(generation, dict) else None
            )
            if actual_design_version != approved_digest:
                collector.error(
                    "design_version_mismatch",
                    "$.generation.designVersion",
                    f"must equal supplied designSha256 {approved_digest!r}",
                )

    cases = payload.get("testCases")
    if not isinstance(cases, list):
        collector.error("invalid_type", "$.testCases", "must be an array")
        return collector, summary
    if not cases and not allow_empty:
        collector.error("too_few_items", "$.testCases", "must contain at least one test case")
    summary["testCaseCount"] = len(cases)

    seen_case_ids: set[str] = set()
    seen_scenarios: dict[str, tuple[str, int]] = {}
    point_refs: set[str] = set()
    requirement_refs: set[str] = set()
    for index, case in enumerate(cases):
        path = f"$.testCases[{index}]"
        if not check_keys(
            case, path, collector, required=REQUIRED_CASE_KEYS, allowed=CASE_KEYS
        ):
            continue
        case_id = case.get("id")
        if check_string(case_id, f"{path}.id", collector, pattern=CASE_ID_RE):
            if case_id in seen_case_ids:
                collector.error("duplicate_case_id", f"{path}.id", f"duplicate case ID {case_id!r}")
            seen_case_ids.add(case_id)
        point_id = case.get("testPointId")
        if check_string(point_id, f"{path}.testPointId", collector, pattern=TEST_POINT_ID_RE):
            point_refs.add(point_id)
            if design is not None and point_id not in design_ids:
                collector.error(
                    "unknown_test_point",
                    f"{path}.testPointId",
                    f"test point {point_id!r} does not exist in the supplied design",
                )
        check_string(case.get("title"), f"{path}.title", collector)
        refs = check_string_array(
            case.get("requirementRefs"),
            f"{path}.requirementRefs",
            collector,
            minimum=1,
            pattern=REQUIREMENT_ID_RE,
        )
        requirement_refs.update(refs)
        if design is not None:
            for ref in refs:
                if ref not in design_requirement_ids:
                    collector.error(
                        "unknown_requirement_ref",
                        f"{path}.requirementRefs",
                        f"requirement {ref!r} is not referenced by any supplied test point",
                    )
        check_string_array(case.get("modulePath"), f"{path}.modulePath", collector, minimum=1)
        priority = case.get("priority")
        if not isinstance(priority, str) or priority not in PRIORITIES:
            collector.error(
                "invalid_priority",
                f"{path}.priority",
                f"must be one of {sorted(PRIORITIES)}",
            )
        check_string_array(case.get("risk"), f"{path}.risk", collector, minimum=1)
        check_string_array(case.get("preconditions"), f"{path}.preconditions", collector, minimum=0)
        check_string_array(case.get("tags"), f"{path}.tags", collector, minimum=0)
        if "sourceRefs" in case:
            check_string_array(case["sourceRefs"], f"{path}.sourceRefs", collector, minimum=1)
        test_data = case.get("testData")
        if not isinstance(test_data, dict):
            collector.error("invalid_type", f"{path}.testData", "must be an object")
        else:
            recursively_check_placeholders(test_data, f"{path}.testData", collector)

        steps = case.get("steps")
        if not isinstance(steps, list):
            collector.error("invalid_type", f"{path}.steps", "must be an array")
        elif not steps:
            collector.error("too_few_items", f"{path}.steps", "must contain at least one step")
        else:
            summary["stepCount"] += len(steps)
            for step_index, step in enumerate(steps):
                step_path = f"{path}.steps[{step_index}]"
                if check_keys(
                    step,
                    step_path,
                    collector,
                    required=STEP_KEYS,
                    allowed=STEP_KEYS,
                ):
                    check_string(step.get("action"), f"{step_path}.action", collector)
                    check_string(step.get("expected"), f"{step_path}.expected", collector)

        if isinstance(case_id, str) and CASE_ID_RE.fullmatch(case_id):
            fingerprint = scenario_fingerprint(case)
            if fingerprint in seen_scenarios:
                first_id, first_index = seen_scenarios[fingerprint]
                collector.error(
                    "duplicate_case_content",
                    path,
                    (
                        f"scenario content duplicates {first_id!r} at "
                        f"$.testCases[{first_index}]; merge trace metadata instead of "
                        "keeping the same scenario under another ID"
                    ),
                )
            else:
                seen_scenarios[fingerprint] = (case_id, index)

    if design is not None:
        raw_points = design.get("testPoints") if isinstance(design, dict) else design
        if not isinstance(raw_points, list):
            raw_points = []
        points_by_id = {
            (point.get("id") or point.get("testPointId")): point
            for point in raw_points
            if isinstance(point, dict)
            and isinstance(point.get("id") or point.get("testPointId"), str)
        }
        for index, case in enumerate(cases):
            if not isinstance(case, dict):
                continue
            case_point_id = case.get("testPointId")
            point = points_by_id.get(case_point_id) if isinstance(case_point_id, str) else None
            refs = case.get("requirementRefs")
            point_refs_for_case = point.get("requirementRefs") if isinstance(point, dict) else None
            if isinstance(refs, list) and isinstance(point_refs_for_case, list):
                valid_refs = {ref for ref in refs if isinstance(ref, str)}
                valid_point_refs = {
                    ref for ref in point_refs_for_case if isinstance(ref, str)
                }
                invalid = sorted(valid_refs - valid_point_refs)
                if invalid:
                    collector.error(
                        "requirement_not_on_test_point",
                        f"$.testCases[{index}].requirementRefs",
                        "case references requirements not declared by its test point: "
                        + ", ".join(invalid),
                    )

    summary.update(
        {
            "uniqueTestCaseCount": len(seen_case_ids),
            "referencedTestPointCount": len(point_refs),
            "referencedRequirementCount": len(requirement_refs),
            "designTestPointCount": len(design_ids) if design is not None else None,
            "designRequirementCount": len(design_requirement_ids) if design is not None else None,
        }
    )
    return collector, summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Validate canonical test-case JSON. Optionally cross-check testPointId and "
            "requirementRefs against validate_design.py's JSON report."
        )
    )
    parser.add_argument("cases", help="Canonical test-case JSON file")
    parser.add_argument("--design", help="Parsed design JSON report from validate_design.py")
    parser.add_argument("--report", help="Optional JSON report output path")
    parser.add_argument("--allow-empty", action="store_true", help="Validate an explicitly emptied manual collection")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        cases_path = Path(args.cases).expanduser().resolve(strict=True)
        payload, cases_bytes = load_json_snapshot(cases_path)
        design_path: Path | None = None
        design = None
        if args.design:
            design_path = Path(args.design).expanduser().resolve(strict=True)
            design, design_bytes = load_json_snapshot(design_path)
        else:
            design_bytes = None
        collector, summary = validate(payload, design, allow_empty=args.allow_empty)
        if design_path is not None:
            verify_design_source_snapshot(design, design_path, collector)
        report = {
            "schemaVersion": SCHEMA_VERSION,
            "ok": not collector.errors,
            "cases": str(cases_path),
            "casesSha256": hashlib.sha256(cases_bytes).hexdigest(),
            "design": str(design_path) if design_path else None,
            "declaredSourceDesignSha256": (
                design.get("designSha256")
                if isinstance(design, dict) and isinstance(design.get("designSha256"), str)
                else None
            ),
            "designReportSha256": (
                hashlib.sha256(design_bytes).hexdigest() if design_bytes is not None else None
            ),
            "summary": {
                **summary,
                "errorCount": len(collector.errors),
                "warningCount": len(collector.warnings),
            },
            "errors": collector.errors,
            "warnings": collector.warnings,
        }
        serialized = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.report:
            resolved_report = Path(args.report).expanduser().resolve()
            if resolved_report == cases_path or (
                design_path is not None and resolved_report == design_path
            ):
                raise ValueError("report path must not overwrite a source input")
            atomic_write_text(Path(args.report), serialized)
        sys.stdout.write(serialized)
        return 0 if report["ok"] else 1
    except (OSError, ValueError, json.JSONDecodeError) as error:
        emit(
            {
                "schemaVersion": SCHEMA_VERSION,
                "ok": False,
                "cases": args.cases,
                "design": args.design,
                "summary": {"errorCount": 1, "warningCount": 0},
                "errors": [{"code": "input_error", "path": "$", "message": str(error)}],
                "warnings": [],
            }
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
