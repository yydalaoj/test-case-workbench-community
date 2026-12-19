#!/usr/bin/env python3
"""Validate test-cases-xml-v1 documents and JSON/XML semantic equivalence."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Mapping, NoReturn, Optional, Sequence


DEFAULT_XSD = Path(__file__).resolve().parent.parent / "assets" / "test-cases-xml-v1.xsd"


class XmlValidationError(ValueError):
    """Raised when XML is malformed, invalid, or semantically lossy."""


def _fail(message: str) -> NoReturn:
    raise XmlValidationError(message)


def _parse_xml(xml_path: Path) -> ET.Element:
    try:
        xml_bytes = xml_path.read_bytes()
    except OSError as exc:
        _fail(f"cannot read XML {xml_path}: {exc}")
    try:
        xml_text = xml_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        _fail(f"XML must be UTF-8 ({xml_path}): {exc}")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", xml_text, flags=re.IGNORECASE):
        _fail("XML must not contain DOCTYPE or ENTITY declarations")
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        _fail(f"XML is not well formed ({xml_path}): {exc}")
    return root


def _assert_safe_utf8_markup(path: Path, label: str) -> None:
    try:
        payload = path.read_bytes()
    except OSError as exc:
        _fail(f"cannot read {label} {path}: {exc}")
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        _fail(f"{label} must be UTF-8 ({path}): {exc}")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, flags=re.IGNORECASE):
        _fail(f"{label} must not contain DOCTYPE or ENTITY declarations")


def _required_attr(element: ET.Element, name: str, path: str) -> str:
    value = element.get(name)
    if value is None:
        _fail(f"{path} is missing @{name}")
    return value


def _check_attributes(
    element: ET.Element, *, required: set[str], allowed: set[str], path: str
) -> None:
    missing = sorted(required - set(element.attrib))
    unknown = sorted(set(element.attrib) - allowed)
    if missing:
        _fail(f"{path} is missing required attribute(s): {', '.join(missing)}")
    if unknown:
        _fail(f"{path} has unsupported attribute(s): {', '.join(unknown)}")


def _check_child_order(element: ET.Element, expected: List[str], path: str) -> None:
    actual = [child.tag for child in element]
    if actual != expected:
        _fail(f"{path} child order must be {expected!r}, got {actual!r}")


def _check_element_only(element: ET.Element, path: str) -> None:
    if element.text and element.text.strip():
        _fail(f"{path} contains unexpected mixed text")
    for child in element:
        if child.tail and child.tail.strip():
            _fail(f"{path} contains unexpected text after <{child.tag}>")


def _required_text(parent: ET.Element, name: str, path: str) -> str:
    children = parent.findall(name)
    if len(children) != 1:
        _fail(f"{path} must contain exactly one <{name}> element")
    child = children[0]
    if child.attrib:
        _fail(f"{path}/{name} must not have attributes")
    if len(child):
        _fail(f"{path}/{name} must not have child elements")
    return child.text or ""


def _texts(parent: ET.Element, container: str, item: str, path: str) -> List[str]:
    containers = parent.findall(container)
    if len(containers) != 1:
        _fail(f"{path} must contain exactly one <{container}> element")
    container_element = containers[0]
    if container_element.attrib:
        _fail(f"{path}/{container} must not have attributes")
    _check_element_only(container_element, f"{path}/{container}")
    if any(child.tag != item for child in container_element):
        _fail(f"{path}/{container} may contain only <{item}> elements")
    values: List[str] = []
    for child in container_element:
        if child.attrib or len(child):
            _fail(f"{path}/{container}/{item} must contain text only")
        values.append(child.text or "")
    return values


def _optional_texts(
    parent: ET.Element, container: str, item: str, path: str
) -> Optional[List[str]]:
    containers = parent.findall(container)
    if len(containers) > 1:
        _fail(f"{path} must contain at most one <{container}> element")
    if not containers:
        return None
    return _texts(parent, container, item, path)


def _reject_duplicate_json_keys(pairs: Sequence[tuple[str, Any]]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            _fail(f"JSON contains duplicate object key {key!r}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> NoReturn:
    _fail(f"embedded testData JSON contains non-standard numeric value {value}")


def _validate_canonical_model(document: Any, *, allow_empty: bool = False) -> None:
    try:
        import validate_cases  # type: ignore
    except ImportError as exc:
        _fail(f"cannot load validate_cases.py: {exc}")
    try:
        collector, _summary = validate_cases.validate(document, None, allow_empty=allow_empty)
    except Exception as exc:
        _fail(f"canonical semantic validator failed unexpectedly: {exc}")
    if collector.errors:
        displayed = collector.errors[:10]
        details = "; ".join(
            f"{item.get('path', '$')}: {item.get('message', item.get('code', 'invalid'))}"
            for item in displayed
        )
        remainder = len(collector.errors) - len(displayed)
        if remainder:
            details += f"; and {remainder} more error(s)"
        _fail(f"XML does not represent a canonical test-case bundle: {details}")


def xml_to_semantic_model(xml_path: Path, *, allow_empty: bool = False) -> Dict[str, Any]:
    """Parse XML into the canonical JSON semantic model used for comparison."""

    root = _parse_xml(xml_path)
    if root.tag != "testCaseBundle":
        _fail(f"root element must be <testCaseBundle>, got <{root.tag}>")
    _check_attributes(
        root,
        required={"schemaVersion", "runId", "designVersion"},
        allowed={"schemaVersion", "runId", "designVersion"},
        path="testCaseBundle",
    )
    _check_element_only(root, "testCaseBundle")
    _check_child_order(root, ["requirement", "testCases"], "testCaseBundle")

    requirement_elements = root.findall("requirement")
    cases_containers = root.findall("testCases")
    if len(requirement_elements) != 1:
        _fail("<testCaseBundle> must contain exactly one <requirement>")
    if len(cases_containers) != 1:
        _fail("<testCaseBundle> must contain exactly one <testCases>")

    requirement_element = requirement_elements[0]
    _check_attributes(
        requirement_element,
        required={"id"},
        allowed={"id"},
        path="requirement",
    )
    _check_element_only(requirement_element, "requirement")
    requirement_child_order = ["title"]
    if requirement_element.findall("sourceRefs"):
        requirement_child_order.append("sourceRefs")
    _check_child_order(requirement_element, requirement_child_order, "requirement")
    requirement: Dict[str, Any] = {
        "id": _required_attr(requirement_element, "id", "requirement"),
        "title": _required_text(requirement_element, "title", "requirement"),
    }
    requirement_sources = _optional_texts(
        requirement_element,
        "sourceRefs",
        "sourceRef",
        "requirement",
    )
    if requirement_sources is not None:
        requirement["sourceRefs"] = requirement_sources

    cases: List[Dict[str, Any]] = []
    cases_container = cases_containers[0]
    if cases_container.attrib:
        _fail("testCases must not have attributes")
    _check_element_only(cases_container, "testCases")
    if any(child.tag != "testCase" for child in cases_container):
        _fail("testCases may contain only <testCase> elements")
    for case_index, case_element in enumerate(cases_container.findall("testCase")):
        case_path = f"testCases[{case_index}]"
        _check_attributes(
            case_element,
            required={"id", "testPointId", "priority"},
            allowed={"id", "testPointId", "priority"},
            path=case_path,
        )
        _check_element_only(case_element, case_path)
        case_child_order = [
            "title",
            "requirementRefs",
            "modulePath",
            "risks",
            "preconditions",
            "steps",
            "testData",
            "tags",
        ]
        if case_element.findall("sourceRefs"):
            case_child_order.append("sourceRefs")
        _check_child_order(case_element, case_child_order, case_path)
        steps_containers = case_element.findall("steps")
        if len(steps_containers) != 1:
            _fail(f"{case_path} must contain exactly one <steps> element")

        steps: List[Dict[str, str]] = []
        steps_container = steps_containers[0]
        if steps_container.attrib:
            _fail(f"{case_path}.steps must not have attributes")
        _check_element_only(steps_container, f"{case_path}.steps")
        if any(child.tag != "step" for child in steps_container):
            _fail(f"{case_path}.steps may contain only <step> elements")
        for step_index, step_element in enumerate(steps_container.findall("step"), start=1):
            _check_attributes(
                step_element,
                required={"index"},
                allowed={"index"},
                path=f"{case_path}.steps[{step_index - 1}]",
            )
            _check_element_only(
                step_element, f"{case_path}.steps[{step_index - 1}]"
            )
            _check_child_order(
                step_element,
                ["action", "expected"],
                f"{case_path}.steps[{step_index - 1}]",
            )
            xml_index = _required_attr(step_element, "index", f"{case_path}.steps")
            if xml_index != str(step_index):
                _fail(
                    f"{case_path}.steps has non-contiguous index {xml_index!r}; "
                    f"expected {step_index}"
                )
            steps.append(
                {
                    "action": _required_text(
                        step_element, "action", f"{case_path}.steps[{step_index - 1}]"
                    ),
                    "expected": _required_text(
                        step_element,
                        "expected",
                        f"{case_path}.steps[{step_index - 1}]",
                    ),
                }
            )

        test_data_elements = case_element.findall("testData")
        if len(test_data_elements) != 1:
            _fail(f"{case_path} must contain exactly one <testData> element")
        test_data_element = test_data_elements[0]
        _check_attributes(
            test_data_element,
            required={"encoding"},
            allowed={"encoding"},
            path=f"{case_path}.testData",
        )
        if len(test_data_element):
            _fail(f"{case_path}.testData must contain JSON text only")
        if test_data_element.get("encoding") != "json":
            _fail(f"{case_path}.testData must use encoding=\"json\"")
        try:
            test_data = json.loads(
                test_data_element.text or "",
                object_pairs_hook=_reject_duplicate_json_keys,
                parse_constant=_reject_json_constant,
            )
        except json.JSONDecodeError as exc:
            _fail(f"{case_path}.testData is not valid JSON: {exc}")
        if not isinstance(test_data, dict):
            _fail(f"{case_path}.testData JSON must decode to an object")

        case: Dict[str, Any] = {
            "id": _required_attr(case_element, "id", case_path),
            "testPointId": _required_attr(case_element, "testPointId", case_path),
            "priority": _required_attr(case_element, "priority", case_path),
            "title": _required_text(case_element, "title", case_path),
            "requirementRefs": _texts(
                case_element,
                "requirementRefs",
                "requirementRef",
                case_path,
            ),
            "modulePath": _texts(case_element, "modulePath", "module", case_path),
            "risk": _texts(case_element, "risks", "risk", case_path),
            "preconditions": _texts(
                case_element, "preconditions", "precondition", case_path
            ),
            "steps": steps,
            "testData": test_data,
            "tags": _texts(case_element, "tags", "tag", case_path),
        }
        case_sources = _optional_texts(
            case_element, "sourceRefs", "sourceRef", case_path
        )
        if case_sources is not None:
            case["sourceRefs"] = case_sources
        cases.append(case)

    model = {
        "schemaVersion": _required_attr(root, "schemaVersion", "testCaseBundle"),
        "requirement": requirement,
        "generation": {
            "runId": _required_attr(root, "runId", "testCaseBundle"),
            "designVersion": _required_attr(
                root, "designVersion", "testCaseBundle"
            ),
        },
        "testCases": cases,
    }
    _validate_canonical_model(model, allow_empty=allow_empty)
    return model


def verify_json_xml_semantics(
    json_document: Mapping[str, Any], xml_path: Path, *, allow_empty: bool = False
) -> None:
    """Fail if parsing the XML does not reconstruct the canonical JSON exactly."""

    reconstructed = xml_to_semantic_model(xml_path, allow_empty=allow_empty)
    if reconstructed == json_document:
        return

    expected_cases = json_document.get("testCases")
    actual_cases = reconstructed.get("testCases")
    if isinstance(expected_cases, list) and isinstance(actual_cases, list):
        expected_ids = [case.get("id") for case in expected_cases]
        actual_ids = [case.get("id") for case in actual_cases]
        if len(expected_cases) != len(actual_cases):
            _fail(
                "JSON/XML semantic mismatch: test case count differs "
                f"({len(expected_cases)} != {len(actual_cases)})"
            )
        if expected_ids != actual_ids:
            _fail(
                "JSON/XML semantic mismatch: ordered test case IDs differ "
                f"({expected_ids!r} != {actual_ids!r})"
            )
        for case_index, (expected, actual) in enumerate(
            zip(expected_cases, actual_cases)
        ):
            if expected != actual:
                for key in sorted(set(expected) | set(actual)):
                    if expected.get(key) != actual.get(key):
                        _fail(
                            "JSON/XML semantic mismatch at "
                            f"testCases[{case_index}].{key}: "
                            f"{expected.get(key)!r} != {actual.get(key)!r}"
                        )

    for key in ("schemaVersion", "requirement", "generation"):
        if json_document.get(key) != reconstructed.get(key):
            _fail(
                f"JSON/XML semantic mismatch at {key}: "
                f"{json_document.get(key)!r} != {reconstructed.get(key)!r}"
            )
    _fail("JSON/XML semantic mismatch")


def validate_xsd(xml_path: Path, xsd_path: Path) -> str:
    """Validate with lxml when installed, otherwise use the xmllint executable."""

    _assert_safe_utf8_markup(xml_path, "XML")
    if not xsd_path.is_file():
        _fail(f"XSD does not exist or is not a file: {xsd_path}")
    _assert_safe_utf8_markup(xsd_path, "XSD")

    try:
        from lxml import etree  # type: ignore
    except ImportError:
        etree = None

    if etree is not None:
        parser = etree.XMLParser(
            resolve_entities=False,
            no_network=True,
            load_dtd=False,
        )
        try:
            schema_document = etree.parse(str(xsd_path), parser)
            schema = etree.XMLSchema(schema_document)
            xml_document = etree.parse(str(xml_path), parser)
            schema.assertValid(xml_document)
        except (OSError, etree.XMLSyntaxError, etree.XMLSchemaParseError) as exc:
            _fail(f"lxml could not parse XML/XSD: {exc}")
        except etree.DocumentInvalid as exc:
            errors = "; ".join(str(item) for item in exc.error_log)
            _fail(f"XSD validation failed: {errors or exc}")
        return "lxml"

    xmllint = shutil.which("xmllint")
    if xmllint:
        try:
            result = subprocess.run(
                [
                    xmllint,
                    "--nonet",
                    "--noout",
                    "--schema",
                    str(xsd_path),
                    str(xml_path),
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            _fail("xmllint did not finish within 30 seconds")
        except OSError as exc:
            _fail(f"could not execute xmllint: {exc}")
        if result.returncode != 0:
            details = (result.stderr or result.stdout).strip()
            _fail(f"XSD validation failed via xmllint: {details}")
        return "xmllint"

    _fail(
        "no XSD validator is available: install Python package 'lxml' or make "
        "the 'xmllint' executable available. XML structural checks were completed, "
        "but delivery requires XSD validation."
    )


def _load_json(json_path: Path, *, allow_empty: bool = False) -> Dict[str, Any]:
    try:
        with json_path.open("r", encoding="utf-8") as handle:
            document = json.load(
                handle,
                object_pairs_hook=_reject_duplicate_json_keys,
                parse_constant=_reject_json_constant,
            )
    except OSError as exc:
        _fail(f"cannot read JSON {json_path}: {exc}")
    except (UnicodeError, json.JSONDecodeError) as exc:
        _fail(f"input is not valid UTF-8 JSON ({json_path}): {exc}")
    if not isinstance(document, dict):
        _fail("JSON root must be an object")
    _validate_canonical_model(document, allow_empty=allow_empty)
    return document


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate internal test-cases-xml-v1 XML and optional JSON equivalence."
    )
    parser.add_argument("--xml", type=Path, required=True, help="XML file to validate")
    parser.add_argument(
        "--xsd",
        type=Path,
        default=DEFAULT_XSD,
        help=f"XSD path (default: {DEFAULT_XSD})",
    )
    parser.add_argument(
        "--json",
        type=Path,
        help="Canonical JSON to compare losslessly with the XML",
    )
    parser.add_argument(
        "--skip-xsd",
        action="store_true",
        help=(
            "Skip XSD validation only; XML structure/semantics and optional JSON "
            "equivalence still run. Intended for diagnostics, not delivery."
        ),
    )
    parser.add_argument("--allow-empty", action="store_true", help="Validate an explicitly emptied manual collection")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    try:
        # Parse and reconstruct first so useful structural errors are reported even
        # when the environment lacks an XSD engine.
        xml_to_semantic_model(args.xml, allow_empty=args.allow_empty)
        if args.json:
            verify_json_xml_semantics(_load_json(args.json, allow_empty=args.allow_empty), args.xml, allow_empty=args.allow_empty)
        engine = "skipped"
        if not args.skip_xsd:
            engine = validate_xsd(args.xml, args.xsd)
    except XmlValidationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    equivalence = " and JSON equivalence" if args.json else ""
    print(
        f"Validated {args.xml}: XML structure{equivalence} passed; "
        f"XSD engine={engine}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
