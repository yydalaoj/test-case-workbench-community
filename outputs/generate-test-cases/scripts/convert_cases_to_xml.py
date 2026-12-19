#!/usr/bin/env python3
"""Convert canonical test-case JSON to the internal test-cases-xml-v1 format."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Mapping, NoReturn, Optional, Sequence, Set


DEFAULT_XSD = Path(__file__).resolve().parent.parent / "assets" / "test-cases-xml-v1.xsd"

TOP_LEVEL_KEYS = {"schemaVersion", "requirement", "generation", "testCases"}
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
STEP_KEYS = {"action", "expected"}


class ConversionError(ValueError):
    """Raised when canonical JSON cannot be converted without data loss."""


def _fail(message: str) -> NoReturn:
    raise ConversionError(message)


def _expect_object(value: Any, path: str) -> Dict[str, Any]:
    if not isinstance(value, dict):
        _fail(f"{path} must be an object")
    return value


def _check_keys(
    value: Mapping[str, Any], *, required: Set[str], allowed: Set[str], path: str
) -> None:
    missing = sorted(required - set(value))
    unknown = sorted(set(value) - allowed)
    if missing:
        _fail(f"{path} is missing required field(s): {', '.join(missing)}")
    if unknown:
        _fail(
            f"{path} contains unknown field(s) that would be lost in XML: "
            f"{', '.join(unknown)}"
        )


def _expect_string(value: Any, path: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        _fail(f"{path} must be a string")
    if not allow_empty and not value.strip():
        _fail(f"{path} must be a non-empty string")
    _validate_xml_chars(value, path)
    return value


def _expect_string_list(
    value: Any, path: str, *, allow_empty: bool, unique: bool = True
) -> List[str]:
    if not isinstance(value, list):
        _fail(f"{path} must be an array")
    if not allow_empty and not value:
        _fail(f"{path} must contain at least one item")

    result: List[str] = []
    for index, item in enumerate(value):
        result.append(_expect_string(item, f"{path}[{index}]"))
    if unique and len(set(result)) != len(result):
        _fail(f"{path} must not contain duplicate values")
    return result


def _validate_xml_chars(value: str, path: str) -> None:
    """Reject characters XML 1.0 cannot represent."""

    if "\r" in value:
        _fail(
            f"{path} contains a carriage return (CR), which XML 1.0 normalizes; "
            "use LF for a lossless conversion"
        )
    for character in value:
        codepoint = ord(character)
        if not (
            codepoint in (0x9, 0xA, 0xD)
            or 0x20 <= codepoint <= 0xD7FF
            or 0xE000 <= codepoint <= 0xFFFD
            or 0x10000 <= codepoint <= 0x10FFFF
        ):
            _fail(f"{path} contains an XML 1.0-incompatible character U+{codepoint:04X}")


def validate_canonical_json(document: Any, *, allow_empty: bool = False) -> Dict[str, Any]:
    """Run the structural checks required to perform a lossless conversion."""

    root = _expect_object(document, "$")
    _check_keys(root, required=TOP_LEVEL_KEYS, allowed=TOP_LEVEL_KEYS, path="$")
    _expect_string(root["schemaVersion"], "$.schemaVersion")

    requirement = _expect_object(root["requirement"], "$.requirement")
    _check_keys(
        requirement,
        required={"id", "title"},
        allowed=REQUIREMENT_KEYS,
        path="$.requirement",
    )
    _expect_string(requirement["id"], "$.requirement.id")
    _expect_string(requirement["title"], "$.requirement.title")
    if "sourceRefs" in requirement:
        _expect_string_list(
            requirement["sourceRefs"],
            "$.requirement.sourceRefs",
            allow_empty=False,
        )

    generation = _expect_object(root["generation"], "$.generation")
    _check_keys(
        generation,
        required=GENERATION_KEYS,
        allowed=GENERATION_KEYS,
        path="$.generation",
    )
    _expect_string(generation["runId"], "$.generation.runId")
    _expect_string(generation["designVersion"], "$.generation.designVersion")

    cases = root["testCases"]
    if not isinstance(cases, list):
        _fail("$.testCases must be an array")
    if not cases and not allow_empty:
        _fail("$.testCases must contain at least one item")

    case_ids: Set[str] = set()
    for case_index, raw_case in enumerate(cases):
        case_path = f"$.testCases[{case_index}]"
        case = _expect_object(raw_case, case_path)
        _check_keys(
            case,
            required=CASE_KEYS - {"sourceRefs"},
            allowed=CASE_KEYS,
            path=case_path,
        )

        case_id = _expect_string(case["id"], f"{case_path}.id")
        if case_id in case_ids:
            _fail(f"{case_path}.id duplicates test case ID {case_id!r}")
        case_ids.add(case_id)

        _expect_string(case["testPointId"], f"{case_path}.testPointId")
        _expect_string(case["title"], f"{case_path}.title")
        _expect_string_list(
            case["requirementRefs"], f"{case_path}.requirementRefs", allow_empty=False
        )
        _expect_string_list(
            case["modulePath"], f"{case_path}.modulePath", allow_empty=False
        )

        priority = _expect_string(case["priority"], f"{case_path}.priority")
        if priority not in {"P0", "P1", "P2", "P3"}:
            _fail(f"{case_path}.priority must be one of P0, P1, P2, P3")

        _expect_string_list(case["risk"], f"{case_path}.risk", allow_empty=False)
        _expect_string_list(
            case["preconditions"], f"{case_path}.preconditions", allow_empty=True
        )

        steps = case["steps"]
        if not isinstance(steps, list):
            _fail(f"{case_path}.steps must be an array")
        if not steps:
            _fail(f"{case_path}.steps must contain at least one item")
        for step_index, raw_step in enumerate(steps):
            step_path = f"{case_path}.steps[{step_index}]"
            step = _expect_object(raw_step, step_path)
            _check_keys(
                step, required=STEP_KEYS, allowed=STEP_KEYS, path=step_path
            )
            _expect_string(step["action"], f"{step_path}.action")
            _expect_string(step["expected"], f"{step_path}.expected")

        _expect_object(case["testData"], f"{case_path}.testData")
        try:
            encoded_test_data = json.dumps(
                case["testData"],
                ensure_ascii=False,
                allow_nan=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        except (TypeError, ValueError) as exc:
            _fail(f"{case_path}.testData is not canonical JSON data: {exc}")
        _validate_xml_chars(encoded_test_data, f"{case_path}.testData (encoded JSON)")

        _expect_string_list(case["tags"], f"{case_path}.tags", allow_empty=True)
        if "sourceRefs" in case:
            _expect_string_list(
                case["sourceRefs"], f"{case_path}.sourceRefs", allow_empty=False
            )

    return root


def _append_text(parent: ET.Element, name: str, value: str) -> ET.Element:
    child = ET.SubElement(parent, name)
    child.text = value
    return child


def _append_string_list(
    parent: ET.Element,
    container_name: str,
    item_name: str,
    values: Sequence[str],
) -> ET.Element:
    container = ET.SubElement(parent, container_name)
    for value in values:
        _append_text(container, item_name, value)
    return container


def _canonical_test_data(test_data: Mapping[str, Any]) -> str:
    return json.dumps(
        test_data,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _reject_duplicate_json_keys(pairs: Sequence[tuple[str, Any]]) -> Dict[str, Any]:
    value: Dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            _fail(f"input JSON contains duplicate object key {key!r}")
        value[key] = item
    return value


def build_xml_tree(document: Mapping[str, Any]) -> ET.ElementTree:
    requirement = document["requirement"]
    generation = document["generation"]
    root = ET.Element(
        "testCaseBundle",
        {
            "schemaVersion": document["schemaVersion"],
            "runId": generation["runId"],
            "designVersion": generation["designVersion"],
        },
    )

    requirement_element = ET.SubElement(
        root, "requirement", {"id": requirement["id"]}
    )
    _append_text(requirement_element, "title", requirement["title"])
    if "sourceRefs" in requirement:
        _append_string_list(
            requirement_element,
            "sourceRefs",
            "sourceRef",
            requirement["sourceRefs"],
        )

    cases_element = ET.SubElement(root, "testCases")
    for case in document["testCases"]:
        case_element = ET.SubElement(
            cases_element,
            "testCase",
            {
                "id": case["id"],
                "testPointId": case["testPointId"],
                "priority": case["priority"],
            },
        )
        _append_text(case_element, "title", case["title"])
        _append_string_list(
            case_element,
            "requirementRefs",
            "requirementRef",
            case["requirementRefs"],
        )
        _append_string_list(
            case_element, "modulePath", "module", case["modulePath"]
        )
        _append_string_list(case_element, "risks", "risk", case["risk"])
        _append_string_list(
            case_element,
            "preconditions",
            "precondition",
            case["preconditions"],
        )

        steps_element = ET.SubElement(case_element, "steps")
        for step_index, step in enumerate(case["steps"], start=1):
            step_element = ET.SubElement(
                steps_element, "step", {"index": str(step_index)}
            )
            _append_text(step_element, "action", step["action"])
            _append_text(step_element, "expected", step["expected"])

        test_data_element = _append_text(
            case_element, "testData", _canonical_test_data(case["testData"])
        )
        test_data_element.set("encoding", "json")
        _append_string_list(case_element, "tags", "tag", case["tags"])
        if "sourceRefs" in case:
            _append_string_list(
                case_element,
                "sourceRefs",
                "sourceRef",
                case["sourceRefs"],
            )

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    return tree


def _load_xml_validation_module() -> Any:
    try:
        import validate_cases_xml  # type: ignore
    except ImportError as exc:
        _fail(f"cannot load validate_cases_xml.py: {exc}")
    return validate_cases_xml


def _validate_with_canonical_validator(source: Any, *, allow_empty: bool = False) -> None:
    """Apply the Skill's complete canonical JSON gate before conversion."""

    try:
        import validate_cases  # type: ignore
    except ImportError as exc:
        _fail(f"cannot load validate_cases.py: {exc}")
    try:
        collector, _summary = validate_cases.validate(source, None, allow_empty=allow_empty)
    except Exception as exc:
        _fail(f"canonical JSON validator failed unexpectedly: {exc}")
    if collector.errors:
        displayed = collector.errors[:10]
        details = "; ".join(
            f"{item.get('path', '$')}: {item.get('message', item.get('code', 'invalid'))}"
            for item in displayed
        )
        remainder = len(collector.errors) - len(displayed)
        if remainder:
            details += f"; and {remainder} more error(s)"
        _fail(f"canonical JSON validation failed: {details}")


def convert(
    input_path: Path,
    output_path: Path,
    *,
    xsd_path: Optional[Path] = DEFAULT_XSD,
    validate_xsd: bool = True,
    force: bool = False,
    allow_empty: bool = False,
) -> int:
    try:
        input_resolved = input_path.resolve(strict=False)
        output_resolved = output_path.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        _fail(f"cannot resolve input/output paths safely: {exc}")
    if input_resolved == output_resolved:
        _fail("--input and --output must refer to different paths")
    if output_path.is_symlink():
        _fail(f"refusing to write through output symlink: {output_path}")
    if output_path.exists() and not output_path.is_file():
        _fail(f"output exists and is not a regular file: {output_path}")
    if output_path.exists() and not force:
        _fail(f"output already exists (use --force to replace it): {output_path}")

    try:
        with input_path.open("r", encoding="utf-8") as handle:
            source = json.load(handle, object_pairs_hook=_reject_duplicate_json_keys)
    except OSError as exc:
        _fail(f"cannot read input JSON {input_path}: {exc}")
    except (UnicodeError, json.JSONDecodeError) as exc:
        _fail(f"input is not valid UTF-8 JSON ({input_path}): {exc}")

    _validate_with_canonical_validator(source, allow_empty=allow_empty)
    document = validate_canonical_json(source, allow_empty=allow_empty)
    tree = build_xml_tree(document)
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _fail(f"cannot create output directory {output_path.parent}: {exc}")
    temporary_path: Optional[Path] = None
    try:
        file_descriptor, raw_temporary_path = tempfile.mkstemp(
            prefix=f".{output_path.name}.", suffix=".tmp", dir=str(output_path.parent)
        )
        os.close(file_descriptor)
        temporary_path = Path(raw_temporary_path)
        try:
            tree.write(
                temporary_path,
                encoding="utf-8",
                xml_declaration=True,
                short_empty_elements=True,
            )
        except (OSError, UnicodeError, ValueError) as exc:
            _fail(f"cannot write temporary XML for {output_path}: {exc}")

        validator = _load_xml_validation_module()
        try:
            validator.verify_json_xml_semantics(document, temporary_path, allow_empty=allow_empty)
            if validate_xsd:
                if xsd_path is None:
                    _fail("XSD validation was requested but no XSD path was supplied")
                validator.validate_xsd(temporary_path, xsd_path)
        except (validator.XmlValidationError, OSError) as exc:
            _fail(f"generated XML failed validation: {exc}")

        if output_path.is_symlink():
            _fail(f"output became a symlink during conversion: {output_path}")
        if output_path.exists() and not force:
            _fail(f"output was created during conversion; refusing to replace: {output_path}")
        os.replace(temporary_path, output_path)
        temporary_path = None
    except OSError as exc:
        _fail(f"cannot atomically publish output XML {output_path}: {exc}")
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except OSError:
                pass

    if not output_path.is_file():
        # Defensive guard: os.replace should either succeed or raise.
        _fail(f"atomic output replacement did not create a regular file: {output_path}")

    return len(document["testCases"])


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Convert canonical test-case JSON to internal test-cases-xml-v1, "
            "then run losslessness and XSD validation."
        )
    )
    parser.add_argument("--input", type=Path, required=True, help="Input UTF-8 JSON")
    parser.add_argument("--output", type=Path, required=True, help="Output UTF-8 XML")
    parser.add_argument(
        "--xsd",
        type=Path,
        default=DEFAULT_XSD,
        help=f"XSD path (default: {DEFAULT_XSD})",
    )
    parser.add_argument(
        "--skip-xsd",
        action="store_true",
        help=(
            "Skip XSD validation only; structural and JSON/XML semantic checks still run. "
            "Intended for diagnostics, not delivery."
        ),
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Atomically replace an existing regular output file after validation",
    )
    parser.add_argument("--allow-empty", action="store_true", help="Export an explicitly emptied manual collection")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    try:
        case_count = convert(
            args.input,
            args.output,
            xsd_path=args.xsd,
            validate_xsd=not args.skip_xsd,
            force=args.force,
            allow_empty=args.allow_empty,
        )
    except ConversionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    mode = "semantic checks only" if args.skip_xsd else "semantic and XSD checks"
    print(
        f"Converted {case_count} test case(s) to {args.output} ({mode} passed)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
