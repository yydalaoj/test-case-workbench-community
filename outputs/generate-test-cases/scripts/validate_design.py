#!/usr/bin/env python3
"""Parse and strictly validate the canonical Markdown test design template."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "1.0"
HEADER_RE = re.compile(r"^### (TP-[0-9]{3,})\s+(.+?)\s*$")
FIELD_RE = re.compile(r"^- ([A-Za-z][A-Za-z0-9]*):(?:\s*(.*))?$")
PLACEHOLDER_RE = re.compile(r"(?<![A-Za-z0-9])(?:TODO|TBD)(?![A-Za-z0-9])", re.IGNORECASE)
TEMPLATE_PLACEHOLDER_RE = re.compile(r"<[^<>\n]+>")
REQUIREMENT_ID_RE = re.compile(r"^REQ-[A-Z0-9][A-Z0-9._-]*$")

REQUIRED_FIELDS = (
    "requirementRefs",
    "modulePath",
    "testTypes",
    "methods",
    "layer",
    "risk",
    "preconditions",
    "oracle",
)
OPTIONAL_FIELDS = ("exclusions",)
ALLOWED_FIELDS = set(REQUIRED_FIELDS) | set(OPTIONAL_FIELDS)
RISK_VALUES = {"critical", "high", "medium", "low"}
LAYER_VALUES = {"unit", "integration", "api", "ui", "e2e"}
TEST_TYPE_VALUES = {
    "functional",
    "performance-backend",
    "performance-mobile",
    "compatibility",
    "network",
    "security",
    "data-tracking",
    "release",
    "usability",
}
METHOD_VALUES = {
    "equivalence-partitioning",
    "boundary-value",
    "decision-table",
    "state-transition",
    "scenario",
    "pairwise",
    "error-guessing",
}


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))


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


def split_csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def split_path(value: str) -> list[str]:
    return [item.strip() for item in value.split("/") if item.strip()]


def split_semicolon(value: str) -> list[str]:
    return [item.strip() for item in re.split(r"[;；]", value) if item.strip()]


def parse_design(text: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    points: list[dict[str, Any]] = []
    problems: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    fields: dict[str, tuple[str, int]] = {}

    def problem(code: str, message: str, line: int | None = None, point_id: str | None = None) -> None:
        item: dict[str, Any] = {"code": code, "message": message}
        if line is not None:
            item["line"] = line
        if point_id is not None:
            item["testPointId"] = point_id
        problems.append(item)

    def finalize() -> None:
        nonlocal current, fields
        if current is None:
            return
        point_id = current["id"]
        for required in REQUIRED_FIELDS:
            if required not in fields:
                problem(
                    "missing_field",
                    f"missing required field {required!r}",
                    current["line"],
                    point_id,
                )

        def raw(name: str) -> str:
            return fields.get(name, ("", current["line"]))[0]

        requirement_refs = split_csv(raw("requirementRefs"))
        module_path = split_path(raw("modulePath"))
        test_types = split_csv(raw("testTypes"))
        methods = split_csv(raw("methods"))
        preconditions = split_semicolon(raw("preconditions"))
        exclusions = split_semicolon(raw("exclusions")) if "exclusions" in fields else []
        layer = raw("layer").strip()
        risk = raw("risk").strip()
        oracle = raw("oracle").strip()

        list_fields = {
            "requirementRefs": requirement_refs,
            "modulePath": module_path,
            "testTypes": test_types,
            "methods": methods,
        }
        for name, values in list_fields.items():
            if name in fields and not values:
                problem(
                    "empty_field",
                    f"field {name!r} must contain at least one value",
                    fields[name][1],
                    point_id,
                )
            if len(values) != len(set(values)):
                problem(
                    "duplicate_value",
                    f"field {name!r} contains duplicate values",
                    fields[name][1],
                    point_id,
                )
        if len(preconditions) != len(set(preconditions)):
            problem(
                "duplicate_value",
                "field 'preconditions' contains duplicate values",
                fields.get("preconditions", ("", current["line"]))[1],
                point_id,
            )
        for ref in requirement_refs:
            if not REQUIREMENT_ID_RE.fullmatch(ref):
                problem(
                    "invalid_requirement_ref",
                    f"invalid requirement reference {ref!r}",
                    fields.get("requirementRefs", ("", current["line"]))[1],
                    point_id,
                )
        invalid_types = sorted(set(test_types) - TEST_TYPE_VALUES)
        if invalid_types:
            problem(
                "invalid_test_type",
                "unsupported testTypes: " + ", ".join(invalid_types),
                fields.get("testTypes", ("", current["line"]))[1],
                point_id,
            )
        invalid_methods = sorted(set(methods) - METHOD_VALUES)
        if invalid_methods:
            problem(
                "invalid_method",
                "unsupported methods: " + ", ".join(invalid_methods),
                fields.get("methods", ("", current["line"]))[1],
                point_id,
            )
        if "layer" in fields and layer not in LAYER_VALUES:
            problem(
                "invalid_layer",
                f"unsupported layer {layer!r}; expected one of {sorted(LAYER_VALUES)}",
                fields["layer"][1],
                point_id,
            )
        if "risk" in fields and risk not in RISK_VALUES:
            problem(
                "invalid_risk",
                f"unsupported risk {risk!r}; expected one of {sorted(RISK_VALUES)}",
                fields["risk"][1],
                point_id,
            )
        if "oracle" in fields and not oracle:
            problem("empty_field", "oracle must be non-empty", fields["oracle"][1], point_id)
        for name, (value, line) in fields.items():
            if PLACEHOLDER_RE.search(value) or TEMPLATE_PLACEHOLDER_RE.search(value):
                problem(
                    "placeholder",
                    f"field {name!r} contains a template, TODO, or TBD placeholder",
                    line,
                    point_id,
                )
        if PLACEHOLDER_RE.search(current["title"]) or TEMPLATE_PLACEHOLDER_RE.search(
            current["title"]
        ):
            problem(
                "placeholder",
                "title contains a template, TODO, or TBD placeholder",
                current["line"],
                point_id,
            )

        points.append(
            {
                "id": point_id,
                "title": current["title"],
                "requirementRefs": requirement_refs,
                "modulePath": module_path,
                "testTypes": test_types,
                "methods": methods,
                "layer": layer,
                "risk": risk,
                "preconditions": preconditions,
                "oracle": oracle,
                "exclusions": exclusions,
                "sourceLine": current["line"],
            }
        )
        current = None
        fields = {}

    in_fence = False
    in_test_points = False
    found_test_points_section = False
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.rstrip("\r")
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line == "## Test points":
            if in_test_points:
                finalize()
            if found_test_points_section:
                problem(
                    "duplicate_section",
                    "'## Test points' section must appear exactly once",
                    line_number,
                )
            in_test_points = True
            found_test_points_section = True
            continue
        if in_test_points and line.startswith("## "):
            finalize()
            in_test_points = False
            continue
        if not in_test_points:
            continue
        header_match = HEADER_RE.fullmatch(line)
        if header_match:
            finalize()
            current = {
                "id": header_match.group(1),
                "title": header_match.group(2).strip(),
                "line": line_number,
            }
            if not current["title"]:
                problem("empty_title", "test point title must be non-empty", line_number, current["id"])
            continue
        if line.startswith("### "):
            finalize()
            problem(
                "invalid_header",
                "test point header must be exactly '### TP-001 标题'",
                line_number,
            )
            continue
        field_match = FIELD_RE.fullmatch(line)
        if field_match:
            if current is None:
                problem(
                    "orphan_field",
                    "test point field appears before a valid test point header",
                    line_number,
                )
                continue
            name, value = field_match.group(1), field_match.group(2) or ""
            if name not in ALLOWED_FIELDS:
                problem(
                    "unsupported_field",
                    f"unsupported field {name!r}",
                    line_number,
                    current["id"],
                )
                continue
            if name in fields:
                problem(
                    "duplicate_field",
                    f"field {name!r} appears more than once",
                    line_number,
                    current["id"],
                )
                continue
            fields[name] = (value.strip(), line_number)
            continue
        if current is not None and line.startswith("-"):
            problem(
                "invalid_field_syntax",
                "field line must be exactly '- fieldName: value'",
                line_number,
                current["id"],
            )
        elif line.strip():
            if current is not None:
                problem(
                    "unexpected_content",
                    "unexpected content inside test point; only canonical field lines are allowed",
                    line_number,
                    current["id"],
                )
            else:
                problem(
                    "unexpected_section_content",
                    "only canonical test point headers are allowed in '## Test points'",
                    line_number,
                )
    if in_test_points:
        finalize()

    seen: dict[str, int] = {}
    for point in points:
        point_id = point["id"]
        if point_id in seen:
            problem(
                "duplicate_id",
                f"duplicate test point ID {point_id!r}; first seen on line {seen[point_id]}",
                point["sourceLine"],
                point_id,
            )
        else:
            seen[point_id] = point["sourceLine"]
    if not found_test_points_section:
        problem("missing_section", "missing exact '## Test points' section")
    elif not points:
        problem("no_test_points", "no canonical test point headers were found in '## Test points'")
    return points, problems


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate strict test-design Markdown and emit parsed testPoints as JSON."
    )
    parser.add_argument("design", help="Test design Markdown file")
    parser.add_argument(
        "--report",
        help="Optional JSON report path; stdout always receives the same machine-readable report",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        design_path = Path(args.design).expanduser().resolve(strict=True)
        design_bytes = design_path.read_bytes()
        text = design_bytes.decode("utf-8")
        points, problems = parse_design(text)
        report = {
            "schemaVersion": SCHEMA_VERSION,
            "ok": not problems,
            "design": str(design_path),
            "designSha256": hashlib.sha256(design_bytes).hexdigest(),
            "summary": {
                "testPointCount": len(points),
                "errorCount": len(problems),
                "highRiskTestPointCount": sum(
                    1 for point in points if point["risk"] in {"critical", "high"}
                ),
            },
            "testPoints": points,
            "errors": problems,
        }
        serialized = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.report:
            if Path(args.report).expanduser().resolve() == design_path:
                raise ValueError("report path must not overwrite the source design")
            atomic_write_text(Path(args.report), serialized)
        sys.stdout.write(serialized)
        return 0 if not problems else 1
    except (OSError, UnicodeDecodeError, ValueError) as error:
        emit(
            {
                "schemaVersion": SCHEMA_VERSION,
                "ok": False,
                "design": args.design,
                "summary": {"testPointCount": 0, "errorCount": 1},
                "testPoints": [],
                "errors": [{"code": "io_error", "message": str(error)}],
            }
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())
