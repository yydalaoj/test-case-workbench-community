#!/usr/bin/env python3
"""Export approved test design or canonical test cases to an XMind workbook."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional
from validate_cases import load_json, validate
from validate_design import parse_design


SCHEMA_VERSION = "1.0"
NS = uuid.UUID("9c91ab48-00e9-4aac-9cef-1d67ea55a06d")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_id(seed: str) -> str:
    return uuid.uuid5(NS, seed).hex[:26]


def clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().strip("`")


def make_node(title: str, kind: str, path: str, children: Optional[List[Dict[str, Any]]] = None,
              note: str = "", marker: str = "", meta: Optional[Dict[str, Any]] = None,
              folded: bool = False) -> Dict[str, Any]:
    node: Dict[str, Any] = {
        "id": stable_id(path), "title": clean(title) or "未命名", "kind": kind,
        "children": children or [],
    }
    if note:
        node["note"] = note.strip()
    if marker:
        node["marker"] = marker
    if meta:
        node["meta"] = meta
    if folded:
        node["folded"] = True
    return node


def module_parts(value: Any) -> List[str]:
    parts = [clean(part) for part in value] if isinstance(value, list) else [clean(part) for part in clean(value).split("/")]
    return [part for part in parts if part] or ["未分组模块"]


class ModuleTrie:
    """Prefix tree of module path segments that keeps first-appearance order."""

    def __init__(self) -> None:
        self.children: Dict[str, "ModuleTrie"] = {}
        self.items: List[Any] = []

    def add(self, parts: List[str], item: Any) -> None:
        node = self
        for part in parts:
            node = node.children.setdefault(part, ModuleTrie())
        node.items.append(item)

    def nodes(self, scope: str, build: Callable[[List[Any], str], List[Dict[str, Any]]],
              parent: tuple[str, ...] = ()) -> List[Dict[str, Any]]:
        """Module nodes without childless single chains: a module that holds nothing and has one
        submodule is merged with it, so a lone A/B/C path becomes one "A / B / C" topic."""
        result: List[Dict[str, Any]] = []
        for name, child in self.children.items():
            path = [name]
            while not child.items and len(child.children) == 1:
                name, child = next(iter(child.children.items()))
                path.append(name)
            title = " / ".join(path)
            full_path = parent + tuple(path)
            # Segment boundaries matter: ["A / B"] and ["A", "B"] are distinct paths.
            identity = f"{scope}/module/{json.dumps(full_path, ensure_ascii=False)}"
            result.append(make_node(title, "module", identity,
                                    build(child.items, identity) + child.nodes(scope, build, full_path)))
        return result


def section(lines: List[str], name: str) -> List[str]:
    start = None
    for index, line in enumerate(lines):
        if line.startswith("## ") and line[3:].strip().casefold() == name.casefold():
            start = index + 1
            break
    if start is None:
        return []
    end = len(lines)
    for index in range(start, len(lines)):
        if lines[index].startswith("## "):
            end = index
            break
    return lines[start:end]


def bullet_values(lines: Iterable[str]) -> List[str]:
    return [clean(line[2:]) for line in lines if line.startswith("- ") and clean(line[2:])]


def parse_table(lines: Iterable[str]) -> List[List[str]]:
    rows: List[List[str]] = []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [clean(cell) for cell in line.strip().strip("|").split("|")]
        if cells and all(re.fullmatch(r"[-:]+", cell or "-") for cell in cells):
            continue
        rows.append(cells)
    return rows[1:] if rows else []


def parse_test_points(lines: List[str]) -> List[Dict[str, Any]]:
    points: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    for line in section(lines, "Test points"):
        heading = re.match(r"^###\s+(TP-\d+)\s+(.+)$", line)
        if heading:
            if current:
                points.append(current)
            current = {"id": heading.group(1), "title": clean(heading.group(2)), "fields": {}}
            continue
        if current:
            field = re.match(r"^-\s+([A-Za-z][A-Za-z0-9_-]*):\s*(.*)$", line)
            if field:
                current["fields"][field.group(1)] = clean(field.group(2))
    if current:
        points.append(current)
    return points


def plan_tree(design_path: Path) -> Dict[str, Any]:
    text = read_text(design_path)
    _, errors = parse_design(text)
    if errors:
        raise ValueError("test design validation failed: " + json.dumps(errors, ensure_ascii=False))
    lines = text.splitlines()
    metadata: Dict[str, str] = {}
    for line in lines[:20]:
        field = re.match(r"^-\s+(runId|requirementId|status):\s*(.*)$", line)
        if field:
            metadata[field.group(1)] = clean(field.group(2))
    requirement_id = metadata.get("requirementId", "测试需求")
    root_title = f"测试计划 · {requirement_id}"
    branches: List[Dict[str, Any]] = []

    scope_children = []
    for index, value in enumerate(bullet_values(section(lines, "Scope summary"))):
        parts = value.split(":", 1)
        labels = {"In scope": "测试范围", "Out of scope": "范围之外", "Main risks": "主要风险"}
        label = labels.get(parts[0], parts[0])
        title = f"{label}：{parts[1]}" if len(parts) > 1 else value
        scope_children.append(make_node(title, "detail", f"plan/scope/{index}",
                                        meta={"label": parts[0] if len(parts) > 1 else ""}))
    if scope_children:
        branches.append(make_node("范围与主要风险", "section", "plan/scope", scope_children))

    points = parse_test_points(lines)
    modules = ModuleTrie()
    for point in points:
        fields = point["fields"]
        parts = module_parts(fields.get("modulePath"))
        risk = fields.get("risk", "")
        details: List[Dict[str, Any]] = []
        for label, value in [
            ("需求追溯", fields.get("requirementRefs", "")), ("测试类型", fields.get("testTypes", "")),
            ("设计方法", fields.get("methods", "")), ("测试层级", fields.get("layer", "")),
            ("前置条件", fields.get("preconditions", "")), ("预期结果", fields.get("oracle", "")),
            ("排除项", fields.get("exclusions", "")),
        ]:
            if value:
                details.append(make_node(f"{label}：{value}", "detail", f"plan/{point['id']}/{label}"))
        marker = "priority-1" if risk in {"critical", "high"} else "priority-2" if risk == "medium" else "priority-3"
        modules.add(parts, make_node(
            f"{point['id']} {point['title']}", "test-point", f"plan/{point['id']}", details,
            marker=marker, meta={"risk": risk, "module": " / ".join(parts)},
        ))
    if points:
        branches.append(make_node(f"测试点（{len(points)}）", "section", "plan/test-points",
                                 modules.nodes("plan", lambda items, _: list(items))))

    exclusion_rows = parse_table(section(lines, "Exclusions"))
    if exclusion_rows:
        nodes = []
        for index, row in enumerate(exclusion_rows):
            item = row[0] if row else "排除项"
            reason = row[1] if len(row) > 1 else ""
            refs = row[2] if len(row) > 2 else ""
            note = "；".join(part for part in (reason, f"追溯：{refs}" if refs else "") if part)
            nodes.append(make_node(item, "exclusion", f"plan/exclusion/{index}", note=note))
        branches.append(make_node("明确排除项", "section", "plan/exclusions", nodes))

    issues = bullet_values(section(lines, "Open issues"))
    if issues:
        branches.append(make_node("待澄清与开放问题", "section", "plan/issues", [
            make_node(issue, "issue", f"plan/issue/{index}") for index, issue in enumerate(issues)
        ]))

    root = make_node(root_title, "root", "plan/root", branches, meta=metadata)
    return {"schemaVersion": SCHEMA_VERSION, "kind": "test-plan", "title": root_title,
            "source": str(design_path), "sourceSha256": sha256(design_path), "root": root}


def get_case_items(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    for key in ("testCases", "cases"):
        if isinstance(payload.get(key), list):
            return [item for item in payload[key] if isinstance(item, dict)]
    raise ValueError("test case JSON does not contain testCases or cases array")


def joined(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(clean(item) for item in value if clean(item))
    return clean(value)


def case_node(item: Dict[str, Any]) -> Dict[str, Any]:
    case_id = clean(item.get("id")) or "TC-UNKNOWN"
    title = clean(item.get("title")) or "未命名用例"
    priority = clean(item.get("priority"))
    children: List[Dict[str, Any]] = []
    preconditions = item.get("preconditions")
    preconditions = [clean(value) for value in preconditions if clean(value)] if isinstance(preconditions, list) else []
    if len(preconditions) == 1:
        children.append(make_node(f"前置：{preconditions[0]}", "precondition", f"cases/{case_id}/precondition/0"))
    elif preconditions:
        children.append(make_node("前置条件", "preconditions", f"cases/{case_id}/preconditions", [
            make_node(value, "precondition", f"cases/{case_id}/precondition/{index}")
            for index, value in enumerate(preconditions)
        ]))
    test_data = item.get("testData")
    if isinstance(test_data, dict) and test_data:
        children.append(make_node("测试数据", "data-group", f"cases/{case_id}/data", [
            make_node(f"{key}：{json.dumps(value, ensure_ascii=False)}", "data", f"cases/{case_id}/data/{key}")
            for key, value in test_data.items()
        ]))
    for index, step in enumerate(item.get("steps") or [], 1):
        if not isinstance(step, dict):
            continue
        expected = clean(step.get("expected"))
        children.append(make_node(f"步骤 {index}：{clean(step.get('action'))}", "step", f"cases/{case_id}/step/{index}", [
            make_node(f"预期：{expected}", "expected", f"cases/{case_id}/step/{index}/expected")
        ] if expected else []))
    trace: List[str] = []
    origin = [clean(item.get("testPointId")), joined(item.get("requirementRefs"))]
    if any(origin):
        trace.append(f"追溯：{' · '.join(part for part in origin if part)}")
    for field, label in (("risk", "风险"), ("tags", "标签")):
        if joined(item.get(field)):
            trace.append(f"{label}：{joined(item.get(field))}")
    if trace:
        children.append(make_node("追溯与风险", "trace", f"cases/{case_id}/trace", [
            make_node(value, "trace-detail", f"cases/{case_id}/trace/{index}")
            for index, value in enumerate(trace)
        ], folded=True))
    marker = "priority-1" if priority == "P0" else "priority-2" if priority == "P1" else "priority-3"
    return make_node(f"{case_id} {title}", "test-case", f"cases/{case_id}", children,
                     marker=marker, meta={"priority": priority})


def leaf_cases(items: List[Dict[str, Any]], titles: Dict[str, str], module_identity: str) -> List[Dict[str, Any]]:
    """Group the cases of one leaf module by test point; a 1:1 point stays a bare case."""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for item in items:
        groups.setdefault(clean(item.get("testPointId")), []).append(case_node(item))
    result: List[Dict[str, Any]] = []
    for point_id, nodes in groups.items():
        if len(nodes) == 1:
            result.extend(nodes)
            continue
        label = titles.get(point_id, "")
        group_title = f"{point_id} {label}" if label and label != point_id else point_id or "未关联测试点"
        result.append(make_node(group_title, "test-point", f"{module_identity}/test-point/{point_id}", nodes))
    return result


def cases_tree(input_path: Path, test_point_titles: Optional[Dict[str, str]] = None, *, allow_empty: bool = False) -> Dict[str, Any]:
    payload = load_json(input_path)
    collector, _ = validate(payload, None, allow_empty=allow_empty)
    if collector.errors:
        raise ValueError("test case validation failed: " + json.dumps(collector.errors, ensure_ascii=False))
    cases = get_case_items(payload)
    requirement = payload.get("requirement") if isinstance(payload.get("requirement"), dict) else {}
    requirement_id = clean(requirement.get("id")) or "测试需求"
    requirement_title = clean(requirement.get("title"))
    root_title = f"测试用例 · {requirement_id}" + (f" · {requirement_title}" if requirement_title else "")
    modules = ModuleTrie()
    for item in cases:
        modules.add(module_parts(item.get("modulePath")), item)
    root = make_node(root_title, "root", "cases/root",
                     modules.nodes("cases", lambda items, identity: leaf_cases(items, test_point_titles or {}, identity)),
                     meta={"caseCount": len(cases)})
    return {"schemaVersion": SCHEMA_VERSION, "kind": "test-cases", "title": root_title,
            "source": str(input_path), "sourceSha256": sha256(input_path), "root": root}


def to_xmind_topic(node: Dict[str, Any], root: bool = False) -> Dict[str, Any]:
    topic: Dict[str, Any] = {"id": node["id"], "title": node["title"]}
    if root:
        topic["structureClass"] = "org.xmind.ui.map.unbalanced"
    if node.get("note"):
        topic["notes"] = {"plain": {"content": node["note"]}}
    if node.get("marker"):
        topic["markers"] = [{"groupId": "priorityMarkers", "markerId": node["marker"]}]
    if node.get("folded") is True:
        topic["branch"] = "folded"
    if node.get("children"):
        topic["children"] = {"attached": [to_xmind_topic(child) for child in node["children"]]}
    return topic


def count_nodes(node: Dict[str, Any]) -> int:
    return 1 + sum(count_nodes(child) for child in node.get("children", []))


def xmind_topic_count(topic: Dict[str, Any], seen: set[str]) -> int:
    identifier = topic.get("id")
    if not isinstance(identifier, str) or not identifier or identifier in seen:
        raise ValueError(f"missing or duplicate XMind topic ID: {identifier}")
    seen.add(identifier)
    return 1 + sum(xmind_topic_count(child, seen) for child in topic.get("children", {}).get("attached", []))


def validate_xmind(path: Path, expected_nodes: Optional[int] = None) -> None:
    if not zipfile.is_zipfile(path):
        raise ValueError("generated XMind is not a ZIP archive")
    with zipfile.ZipFile(path, "r") as archive:
        names = set(archive.namelist())
        required = {"content.json", "metadata.json", "manifest.json"}
        if not required.issubset(names):
            raise ValueError("generated XMind is missing: " + ", ".join(sorted(required - names)))
        content = json.loads(archive.read("content.json").decode("utf-8"))
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    if not isinstance(content, list) or not content or not isinstance(content[0], dict):
        raise ValueError("content.json must contain at least one sheet")
    root = content[0].get("rootTopic")
    if not isinstance(root, dict) or not clean(root.get("title")):
        raise ValueError("XMind sheet must contain a titled root topic")
    entries = manifest.get("file-entries", {}) if isinstance(manifest, dict) else {}
    if not {"content.json", "metadata.json"}.issubset(set(entries)):
        raise ValueError("manifest.json does not declare primary package files")
    actual_nodes = xmind_topic_count(root, set())
    if expected_nodes is not None and actual_nodes != expected_nodes:
        raise ValueError(f"XMind node mismatch: expected {expected_nodes}, got {actual_nodes}")


def write_outputs(tree: Dict[str, Any], xmind_path: Path, tree_path: Optional[Path]) -> Dict[str, Any]:
    xmind_path.parent.mkdir(parents=True, exist_ok=True)
    sheet_id = stable_id(f"sheet/{tree['kind']}/{tree['sourceSha256']}")
    content = [{"id": sheet_id, "class": "sheet", "title": tree["title"],
                "rootTopic": to_xmind_topic(tree["root"], root=True)}]
    manifest = {"file-entries": {"content.json": {}, "metadata.json": {}}}
    descriptor, temporary = tempfile.mkstemp(prefix=".xmind-", dir=xmind_path.parent)
    os.close(descriptor)
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("content.json", json.dumps(content, ensure_ascii=False, separators=(",", ":")))
            archive.writestr("metadata.json", "{}")
            archive.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")))
        validate_xmind(Path(temporary), count_nodes(tree["root"]))
        os.replace(temporary, xmind_path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    if tree_path:
        tree_path.parent.mkdir(parents=True, exist_ok=True)
        tree_path.write_text(json.dumps(tree, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    node_count = count_nodes(tree["root"])
    validate_xmind(xmind_path, node_count)
    return {"schemaVersion": SCHEMA_VERSION, "ok": True, "kind": tree["kind"],
            "nodeCount": node_count, "xmind": str(xmind_path),
            "tree": str(tree_path) if tree_path else None, "sourceSha256": tree["sourceSha256"]}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Export test plan or cases to XMind and preview tree JSON.")
    subs = parser.add_subparsers(dest="mode", required=True)
    plan = subs.add_parser("plan")
    plan.add_argument("--design", required=True)
    plan.add_argument("--output-xmind", required=True)
    plan.add_argument("--output-tree")
    cases = subs.add_parser("cases")
    cases.add_argument("--input", required=True)
    cases.add_argument("--design", help="Approved test design; supplies test point titles for 1:N groups")
    cases.add_argument("--allow-empty", action="store_true", help="Export an explicitly emptied manual collection")
    cases.add_argument("--output-xmind", required=True)
    cases.add_argument("--output-tree")
    validate = subs.add_parser("validate")
    validate.add_argument("--input", required=True)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.mode == "validate":
            source = Path(args.input).expanduser().resolve()
            validate_xmind(source)
            result = {"schemaVersion": SCHEMA_VERSION, "ok": True, "xmind": str(source)}
        else:
            source = Path(args.design if args.mode == "plan" else args.input).expanduser().absolute()
            xmind_path = Path(args.output_xmind).expanduser().absolute()
            tree_path = Path(args.output_tree).expanduser().absolute() if args.output_tree else None
            design_path = Path(args.design).expanduser().absolute() if args.mode == "cases" and args.design else None
            paths = [source, xmind_path] + ([tree_path] if tree_path else []) + ([design_path] if design_path else [])
            for path in paths:
                if any(part.is_symlink() for part in (path, *path.parents)):
                    raise ValueError(f"symlink paths are not allowed: {path}")
            for index, path in enumerate(paths):
                for other in paths[:index]:
                    if path.resolve() == other.resolve() or (path.exists() and other.exists() and path.samefile(other)):
                        raise ValueError("source, XMind output and preview output must be different files")
            if not source.is_file():
                raise ValueError(f"source must be an existing regular file: {source}")
            if args.mode == "plan":
                tree = plan_tree(source)
            else:
                titles = {}
                # A missing design only costs the group titles; the cases remain the source of truth.
                if design_path and design_path.is_file():
                    titles = {point["id"]: point["title"]
                              for point in parse_test_points(read_text(design_path).splitlines())}
                tree = cases_tree(source, titles, allow_empty=args.allow_empty)
            result = write_outputs(tree, xmind_path, tree_path)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    except (OSError, ValueError, json.JSONDecodeError, zipfile.BadZipFile) as exc:
        print(json.dumps({"schemaVersion": SCHEMA_VERSION, "ok": False, "errors": [str(exc)]},
                         ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
