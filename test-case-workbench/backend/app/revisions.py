"""Typed commands for editing a verified design or case collection."""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Point(StrictModel):
    id: str = Field(pattern=r"^TP-[0-9]{3,}$")
    title: str
    requirementRefs: List[str]
    modulePath: List[str]
    testTypes: List[str]
    methods: List[str]
    layer: str
    risk: str
    preconditions: List[str]
    oracle: str
    exclusions: List[str]


class PlanEdit(StrictModel):
    designSha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    points: List[Point] = Field(min_length=1)
    draftId: Optional[str] = None


class CaseVersion(StrictModel):
    caseSha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    revision: Optional[str] = None


class CaseEdit(CaseVersion):
    action: Literal["add", "edit", "delete", "restore"]
    target: str
    changes: Optional[Dict[str, Any]] = None
    draftId: Optional[str] = None


class HumanReview(CaseVersion):
    revision: str
    acceptedGaps: List[str] = Field(default_factory=list)
    reason: str = Field(default="", max_length=2000)


def render_design(text, points, run_id, original, t1_from, source_sha, has_rules):
    """Preserve contextual sections; rebuild references from typed points only."""
    known = {ref for point in original for ref in point["requirementRefs"]}
    covered = {ref for point in points for ref in point.requirementRefs}
    if known != covered:
        raise ValueError("计划必须保留原有需求追溯：" + "、".join(sorted(known ^ covered)))
    fields = {"requirementRefs": ", ", "modulePath": " / ", "testTypes": ", ",
              "methods": ", ", "layer": "", "risk": "", "preconditions": "；",
              "oracle": "", "exclusions": "；"}
    lines = ["## Test points", ""]
    for point in points:
        data = point.model_dump()
        lines.extend([f"### {point.id} {point.title}", ""])
        for key, separator in fields.items():
            value = separator.join(data[key]) if separator else data[key]
            lines.append(f"- {key}: {value}")
        lines.append("")
    if any(len(line.splitlines()) > 1 or "\n" in line or "\r" in line for line in lines):
        raise ValueError("测试点字段不允许换行")
    matrix = ["## Coverage matrix", "", "| Requirement | Test points | Risk | Notes |", "|-|-|-|-|"]
    for ref in sorted(covered):
        group = [p for p in points if ref in p.requirementRefs]
        risk = max((p.risk for p in group), key=lambda r: ["low", "medium", "high", "critical"].index(r))
        matrix.append(f"| {ref} | {', '.join(p.id for p in group)} | {risk} | 人工修订 |")
    matrix.extend(["", "Risk 取关联测试点的最高风险，不代表 T1 原子需求风险。"])
    decisions = ["## Decision table", "", "| 测试点 | 前置条件 | 场景 | 可观察结果 |", "|-|-|-|-|"]
    reverse = ["## Reverse checks", "", "按测试点反查需求、层级和排除项，与覆盖矩阵双向核对："]
    for point in points:
        cells = [point.id, "；".join(point.preconditions), point.title, point.oracle]
        decisions.append("| " + " | ".join(cell.replace("|", r"\|") for cell in cells) + " |")
        reverse.append(f"- {point.id} → {', '.join(point.requirementRefs)}（{point.layer}）："
                       f"{point.title}；排除：{'；'.join(point.exclusions) or '无额外排除'}")

    # A Codex design may have either named sections or an unlabelled table
    # inside Design basis. Drop derived material before inserting the new rows.
    # Codex also summarizes the old points (e.g. path counts) under Design checks.
    # Drop the whole derived section, including subheadings, but retain peer sections.
    for level in (2, 3):
        text = re.sub(r"(?ims)^" + "#" * level
                      + r" +(?:Decision tables?|Reverse checks?|Design checks?|决策表|反向检查|设计检查)[ \t]*\n"
                      + rf".*?(?=^#{{1,{level}}} |\Z)", "", text)

    def remove_decisions(match):
        table = match[0]
        heading = table.splitlines()[0]
        if re.search(r"测试点|决策表|test[ _-]*points?|decision|\bTP\b", heading, re.I):
            return ""
        return table

    text = re.sub(r"(?m)(?:^[ \t]*\|[^\n]*(?:\n|\Z))+", remove_decisions, text)
    text = re.sub(r"(?m)^- (?:runId|reusedT1From|T1 snapshot|rulesRead):.*\n", "", text)
    rules = "继承自父运行的规则读取记录，见 .session_state.json" if has_rules else "父运行未记录规则版本"
    header = (f"- runId: {run_id}\n- reusedT1From: {t1_from}\n"
              f"- T1 snapshot: 沿用原分析的运行标识与登记时间，原文与本次清单 SHA-256 一致：{source_sha}\n"
              f"- rulesRead: {rules}\n")
    title = re.match(r"\A# [^\n]*\n", text)
    text = ((title[0] if title else "# Test design\n") + "\n" + header
            + text[title.end() if title else 0:].lstrip("\n"))
    text = re.sub(r"(?ms)^## Coverage matrix[ \t]*\n.*?(?=^## |\Z)", "", text)
    rebuilt = "\n".join([*decisions, "", *lines, *reverse, "", *matrix, "", ""])
    return re.sub(r"(?ms)^## Test points[ \t]*\n.*?(?=^## |\Z)", lambda _: rebuilt, text, count=1)


def load_trash(connection, row):
    deleted = connection.execute(
        "SELECT case_id,content FROM deleted_cases WHERE run_id=? ORDER BY case_id", (row["id"],)
    ).fetchall()
    return {entry["case_id"]: json.loads(entry["content"]) for entry in deleted}


def apply_case(items, edit, points, trash):
    editable = {"title", "priority", "modulePath", "preconditions", "steps", "testData", "risk", "tags"}
    changes = edit.changes or {}
    if set(changes) - editable:
        raise HTTPException(422, "用例 ID、测试点及需求追溯不可直接修改")
    if bool(changes) != (edit.action in {"add", "edit"}):
        raise HTTPException(422, "操作与编辑字段不匹配")
    target = edit.target
    existing = {item["id"]: item for item in items}
    if edit.action == "add":
        point = next((p for p in points if p["id"] == target), None)
        if not point:
            raise HTTPException(422, "请选择已批准的测试点")
        number = max((int(key[3:]) for key in [*existing, *trash]), default=0) + 1
        item = {**changes, "id": f"TC-{number:03}", "testPointId": target,
                "requirementRefs": point["requirementRefs"]}
        items.append(item)
    elif edit.action == "restore":
        if target not in trash or target in existing:
            raise HTTPException(409, "已删除用例不存在或已恢复")
        item = trash[target]
        items.append(item)
    else:
        if target not in existing:
            raise HTTPException(404, "用例不存在")
        item = existing[target]
        if edit.action == "delete":
            items.remove(item)
        else:
            item.update(changes)
    return item
