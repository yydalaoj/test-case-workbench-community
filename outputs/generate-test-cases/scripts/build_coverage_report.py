#!/usr/bin/env python3
"""Build deterministic design-to-case coverage and traceability metrics."""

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
HIGH_RISK_LABELS = {"critical", "high"}
RISK_VALUES = {"critical", "high", "medium", "low"}
TEST_POINT_ID_RE = re.compile(r"^TP-[0-9]{3,}$")
REQUIREMENT_ID_RE = re.compile(r"^REQ-[A-Z0-9][A-Z0-9._-]*$")


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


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
        raise ValueError(f"refusing output path with a symlink component: {raw_path}")
    path = raw_path.resolve()
    if path.exists():
        raise ValueError(f"refusing to overwrite existing coverage report: {path}")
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


def ratio(covered: int, total: int) -> float | None:
    return round(covered / total, 6) if total else None


def normalize_design(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    if isinstance(payload, dict):
        if payload.get("schemaVersion") != SCHEMA_VERSION:
            errors.append("invalid_design_report: schemaVersion must equal '1.0'")
        if payload.get("ok") is not True:
            errors.append("invalid_design_report: supplied design report must have ok=true")
        digest = payload.get("designSha256")
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
        ):
            errors.append("invalid_design_report: designSha256 must be 64 lowercase hex characters")
    elif isinstance(payload, list):
        errors.append("invalid_design_report: a full validate_design.py report is required")
    points = payload.get("testPoints") if isinstance(payload, dict) else payload
    if not isinstance(points, list):
        errors.append("design must be a validate_design.py report or a testPoints array")
        return [], errors
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, point in enumerate(points):
        if not isinstance(point, dict):
            errors.append(f"design testPoints[{index}] must be an object")
            continue
        point_id = point.get("id") or point.get("testPointId")
        if not isinstance(point_id, str) or not TEST_POINT_ID_RE.fullmatch(point_id):
            errors.append(f"design testPoints[{index}] has no valid ID")
            continue
        if point_id in seen:
            errors.append(f"duplicate design test point ID: {point_id}")
            continue
        seen.add(point_id)
        refs = point.get("requirementRefs")
        if (
            not isinstance(refs, list)
            or not refs
            or not all(
                isinstance(ref, str) and REQUIREMENT_ID_RE.fullmatch(ref) for ref in refs
            )
        ):
            errors.append(f"design test point {point_id} must have non-empty requirementRefs")
            refs = []
        risk = point.get("risk")
        if not isinstance(risk, str) or risk not in RISK_VALUES:
            errors.append(
                f"design test point {point_id} risk must be one of {sorted(RISK_VALUES)}"
            )
            risk = ""
        normalized.append({**point, "id": point_id, "requirementRefs": refs, "risk": risk})
    return normalized, errors


def normalize_cases(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    if not isinstance(payload, dict) or not isinstance(payload.get("testCases"), list):
        return [], ["cases must be an object with a testCases array"]
    cases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, case in enumerate(payload["testCases"]):
        if not isinstance(case, dict):
            errors.append(f"testCases[{index}] must be an object")
            continue
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id:
            errors.append(f"testCases[{index}] has no valid ID")
            continue
        if case_id in seen:
            errors.append(f"duplicate case ID: {case_id}")
            continue
        seen.add(case_id)
        cases.append(case)
    return cases, errors


def validate_case_contract(
    payload: Any, design: Any, design_report_path: Path | None = None, *, allow_empty: bool = False
) -> list[str]:
    """Reuse the canonical validator so coverage never legitimizes malformed input."""
    validator_path = Path(__file__).with_name("validate_cases.py")
    spec = importlib.util.spec_from_file_location("_canonical_validate_cases", validator_path)
    if spec is None or spec.loader is None:
        return [f"cannot load canonical validator: {validator_path}"]
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    collector, _summary = module.validate(payload, design, allow_empty=allow_empty)
    if design_report_path is not None:
        module.verify_design_source_snapshot(design, design_report_path, collector)
    return [
        f"canonical_case_validation:{item['code']}:{item['path']}: {item['message']}"
        for item in collector.errors
    ]


def is_case_high_risk(case: dict[str, Any]) -> bool:
    risk = case.get("risk")
    return isinstance(risk, list) and any(
        isinstance(label, str) and label.strip().lower() in HIGH_RISK_LABELS for label in risk
    )


def build_report(
    design: Any, cases_payload: Any, design_report_path: Path | None = None, *, allow_empty: bool = False
) -> dict[str, Any]:
    points, design_errors = normalize_design(design)
    cases, case_errors = normalize_cases(cases_payload)
    errors = design_errors + case_errors + validate_case_contract(
        cases_payload, design, design_report_path, allow_empty=allow_empty
    )
    if isinstance(design, dict) and isinstance(cases_payload, dict):
        design_digest = design.get("designSha256")
        generation = cases_payload.get("generation")
        case_design_version = generation.get("designVersion") if isinstance(generation, dict) else None
        if isinstance(design_digest, str) and case_design_version != design_digest:
            errors.append(
                "design_version_mismatch: cases generation.designVersion must equal "
                f"design designSha256 {design_digest!r}"
            )
    points_by_id = {point["id"]: point for point in points}
    design_requirement_ids = sorted(
        {ref for point in points for ref in point.get("requirementRefs", [])}
    )
    cases_by_point: dict[str, list[str]] = {point_id: [] for point_id in points_by_id}
    cases_by_requirement: dict[str, list[str]] = {
        requirement_id: [] for requirement_id in design_requirement_ids
    }
    unknown_point_case_ids: list[str] = []
    unknown_requirement_links: list[dict[str, str]] = []
    requirement_not_on_point: list[dict[str, str]] = []
    case_high_risk_ids: list[str] = []
    case_high_risk_point_ids: set[str] = set()
    incomplete_trace_case_ids: set[str] = set()

    for case in cases:
        case_id = case["id"]
        point_id = case.get("testPointId")
        valid_point_link = isinstance(point_id, str) and point_id in cases_by_point
        if valid_point_link:
            cases_by_point[point_id].append(case_id)
        else:
            unknown_point_case_ids.append(case_id)
        if is_case_high_risk(case):
            case_high_risk_ids.append(case_id)
            if valid_point_link:
                case_high_risk_point_ids.add(point_id)
        refs = case.get("requirementRefs")
        if not isinstance(refs, list):
            refs = []
        if not refs or not all(isinstance(ref, str) and ref for ref in refs):
            incomplete_trace_case_ids.add(case_id)
        point_refs = (
            set(points_by_id[point_id].get("requirementRefs", [])) if valid_point_link else set()
        )
        for ref in refs:
            if not isinstance(ref, str) or not ref:
                unknown_requirement_links.append(
                    {"caseId": case_id, "requirementRef": repr(ref)}
                )
                continue
            valid_requirement_link = valid_point_link and ref in point_refs
            if valid_requirement_link and ref in cases_by_requirement:
                cases_by_requirement[ref].append(case_id)
            else:
                unknown_requirement_links.append({"caseId": case_id, "requirementRef": str(ref)})
            if valid_point_link and ref not in point_refs:
                requirement_not_on_point.append(
                    {"caseId": case_id, "testPointId": point_id, "requirementRef": str(ref)}
                )

    uncovered_points = sorted(
        point_id for point_id, case_ids in cases_by_point.items() if not case_ids
    )
    covered_points = sorted(set(points_by_id) - set(uncovered_points))
    uncovered_requirements = sorted(
        requirement_id
        for requirement_id, case_ids in cases_by_requirement.items()
        if not case_ids
    )
    covered_requirements = sorted(set(design_requirement_ids) - set(uncovered_requirements))
    design_high_risk_point_ids = {
        point["id"]
        for point in points
        if str(point.get("risk", "")).strip().lower() in HIGH_RISK_LABELS
    }
    high_risk_points = sorted(design_high_risk_point_ids | case_high_risk_point_ids)
    effective_high_risk_point_ids = set(high_risk_points)
    uncovered_high_risk_points = sorted(
        point_id for point_id in high_risk_points if not cases_by_point.get(point_id)
    )
    covered_high_risk_points = sorted(set(high_risk_points) - set(uncovered_high_risk_points))
    high_risk_requirements = sorted(
        {
            ref
            for point in points
            if point["id"] in effective_high_risk_point_ids
            for ref in point.get("requirementRefs", [])
        }
    )
    covered_high_risk_requirements = sorted(
        requirement_id
        for requirement_id in high_risk_requirements
        if cases_by_requirement.get(requirement_id)
    )
    uncovered_high_risk_requirements = sorted(
        set(high_risk_requirements) - set(covered_high_risk_requirements)
    )
    orphan_cases = sorted(set(unknown_point_case_ids))
    invalid_trace_case_ids = sorted(
        {
            item["caseId"]
            for item in unknown_requirement_links + requirement_not_on_point
        }
        | set(orphan_cases)
        | incomplete_trace_case_ids
    )
    valid_trace_case_count = max(0, len(cases) - len(invalid_trace_case_ids))

    traceability = [
        {
            "testPointId": point_id,
            "risk": points_by_id[point_id].get("risk"),
            "requirementRefs": points_by_id[point_id].get("requirementRefs", []),
            "caseIds": cases_by_point[point_id],
            "covered": bool(cases_by_point[point_id]),
        }
        for point_id in sorted(points_by_id)
    ]
    requirement_traceability = [
        {
            "requirementRef": requirement_id,
            "caseIds": cases_by_requirement[requirement_id],
            "covered": bool(cases_by_requirement[requirement_id]),
            "highRisk": requirement_id in high_risk_requirements,
        }
        for requirement_id in design_requirement_ids
    ]

    trace_valid = (
        not errors
        and not orphan_cases
        and not unknown_requirement_links
        and not requirement_not_on_point
    )
    coverage_complete = (
        not uncovered_points
        and not uncovered_requirements
        and not uncovered_high_risk_points
        and not uncovered_high_risk_requirements
    )
    return {
        "schemaVersion": SCHEMA_VERSION,
        "ok": trace_valid and coverage_complete,
        "traceValid": trace_valid,
        "coverageComplete": coverage_complete,
        "metrics": {
            "testPointFulfillment": {
                "covered": len(covered_points),
                "total": len(points),
                "rate": ratio(len(covered_points), len(points)),
            },
            "requirementTraceability": {
                "covered": len(covered_requirements),
                "total": len(design_requirement_ids),
                "rate": ratio(len(covered_requirements), len(design_requirement_ids)),
                "universe": "requirements declared by approved test points",
            },
            "highRiskTestPointCoverage": {
                "covered": len(covered_high_risk_points),
                "total": len(high_risk_points),
                "rate": ratio(len(covered_high_risk_points), len(high_risk_points)),
            },
            "highRiskRequirementCoverage": {
                "covered": len(covered_high_risk_requirements),
                "total": len(high_risk_requirements),
                "rate": ratio(
                    len(covered_high_risk_requirements), len(high_risk_requirements)
                ),
            },
            "caseTraceabilityCompleteness": {
                "valid": valid_trace_case_count,
                "total": len(cases),
                "rate": ratio(valid_trace_case_count, len(cases)),
            },
            "caseCount": len(cases),
            "caseDeclaredHighRiskCount": len(case_high_risk_ids),
            "highRiskClassification": {
                "designTestPointIds": sorted(design_high_risk_point_ids),
                "caseDeclaredTestPointIds": sorted(case_high_risk_point_ids),
                "effectiveTestPointIds": high_risk_points,
            },
        },
        "gaps": {
            "uncoveredTestPointIds": uncovered_points,
            "uncoveredRequirementRefs": uncovered_requirements,
            "uncoveredHighRiskTestPointIds": uncovered_high_risk_points,
            "uncoveredHighRiskRequirementRefs": uncovered_high_risk_requirements,
            "orphanCaseIds": orphan_cases,
            "unknownRequirementLinks": unknown_requirement_links,
            "requirementNotOnTestPoint": requirement_not_on_point,
        },
        "traceability": {
            "testPoints": traceability,
            "requirements": requirement_traceability,
        },
        "errors": errors,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Build test-point fulfillment, requirement traceability, high-risk coverage, "
            "and gap metrics from parsed design JSON and canonical cases JSON."
        )
    )
    parser.add_argument("design", help="Parsed design report from validate_design.py")
    parser.add_argument("cases", help="Validated canonical test-case JSON")
    parser.add_argument("--output", help="Optional JSON report path")
    gap_group = parser.add_mutually_exclusive_group()
    gap_group.add_argument(
        "--fail-on-gaps",
        action="store_true",
        help="Deprecated compatibility flag; gaps already fail by default",
    )
    gap_group.add_argument(
        "--allow-gaps",
        action="store_true",
        help="Diagnostic mode: exit 0 for valid traceability even when coverage is incomplete",
    )
    parser.add_argument("--allow-empty", action="store_true", help="Report coverage for an explicitly emptied manual collection")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        design_path = Path(args.design).expanduser().resolve(strict=True)
        cases_path = Path(args.cases).expanduser().resolve(strict=True)
        design_payload, design_bytes = load_json_snapshot(design_path)
        cases_payload, cases_bytes = load_json_snapshot(cases_path)
        report = build_report(design_payload, cases_payload, design_path, allow_empty=args.allow_empty)
        report["ok"] = report["traceValid"] and (
            report["coverageComplete"] or args.allow_gaps
        )
        report["design"] = str(design_path)
        report["cases"] = str(cases_path)
        report["designReportSha256"] = hashlib.sha256(design_bytes).hexdigest()
        report["casesSha256"] = hashlib.sha256(cases_bytes).hexdigest()
        serialized = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.output:
            resolved_output = Path(args.output).expanduser().resolve()
            if resolved_output in {design_path, cases_path}:
                raise ValueError("coverage output must not overwrite a source input")
            atomic_write_text(Path(args.output), serialized)
        sys.stdout.write(serialized)
        if not report["traceValid"]:
            return 1
        if not report["coverageComplete"] and not args.allow_gaps:
            return 2
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as error:
        emit(
            {
                "schemaVersion": SCHEMA_VERSION,
                "ok": False,
                "design": args.design,
                "cases": args.cases,
                "metrics": {},
                "gaps": {},
                "traceability": {},
                "errors": [str(error)],
            }
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
