"""Read-only T1 inventory. Never infer the requirement universe from a plan or cases."""
import re
from collections import defaultdict

ID = r"REQ-[A-Z0-9][A-Z0-9._-]*"
HEADER = re.compile(r"^###\s+[\x60*]*(" + ID + r"|CL-[\w.-]+)[\x60*]*(?:\s+|[：:]\s*|$)(.*)")
FIELD = re.compile(r"^[-*]\s+([A-Za-z]+)[:：]\s*(.*)$")
PLACEHOLDER = "The behavior is observable and matches the requirement."


def extract(text):
    """Handle Skill headings and the model API's compact CL list. Ignore incidental IDs."""
    section = current = fence = None
    items, questions, warnings = {}, [], []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line.startswith(("\x60\x60\x60", "~~~")):
            if not fence:
                fence = line[:3]
            elif fence == line[:3]:
                fence = None
            continue
        if fence:
            continue
        if re.match(r"^#{1,2}\s", line):
            current = None
            section = line.lstrip("# ").lower()
            continue
        if section not in ("atomic requirements", "原子需求", "clarifications", "澄清问题", "待澄清问题"):
            continue
        atomic = section in ("atomic requirements", "原子需求")
        heading = HEADER.match(line)
        if line.startswith("### "):
            current = None
            if not heading or atomic != heading[1].startswith("REQ-"):
                if atomic:
                    warnings.append(f"T1 第 {number} 行的需求编号无法识别")
                continue
            key, title = heading.groups()
            if key in items:
                warnings.append(f"T1 第 {number} 行重复声明 {key}")
                continue
            current = {"id": key, "title": title.strip(" \x60"), "line": number}
            if atomic:
                items[key] = current
            else:
                questions.append(current)
            continue
        compact = re.match(r"^[-*]\s+(CL-[\w.-]+)[:：]\s*(.*)", line)
        if compact and not atomic:
            current = None
            questions.append({"id": compact[1], "question": compact[2], "line": number})
        field = FIELD.match(line)
        if field and current is not None and field[1] in (
            "statement", "acceptanceCriteria", "risk", "sourceRefs", "status",
            "relatedRequirements", "question", "critical", "answer",
        ):
            current[field[1]] = field[2].strip().strip("\x60")
    return items, questions, warnings


def locations(ref, line_count):
    """Only resolve explicit line numbers for the single registered source."""
    if not line_count or not re.search(r"\bSRC-001\b", ref) or re.search(r"SRC-(?!001\b)", ref):
        return []
    numbers = set()
    for group in re.findall(r"\bL\s*(\d+(?:\s*[-–—~至、,，]\s*L?\d+)*)", ref):
        for part in re.split("[、,，]", group):
            bounds = re.findall(r"\d+", part)
            if not bounds or any(len(n)>8 for n in bounds):
                return []
            start, end = int(bounds[0]), int(bounds[-1])
            if not 1 <= start <= end <= line_count or end-start > 500:
                return []
            numbers.update(range(start, end+1))
    return sorted(numbers)


def inventory(text, source, points, cases):
    items, questions, warnings = extract(text)
    linked = defaultdict(list)
    for q in questions:
        if q.get("status") in ("answered", "resolved", "closed") and q.get("answer"):
            continue
        for ref in re.findall(ID, q.get("relatedRequirements", "")):
            linked[ref].append(q["id"])
    by_point = {p["id"]:p for p in points or []}
    missing_refs = set()
    for item in items.values():
        item["points"], item["cases"] = [], []
    for p in by_point.values():
        for ref in set(p["requirementRefs"]):
            if ref in items:
                items[ref]["points"].append({"id":p["id"], "title":p["title"]})
            else:
                missing_refs.add(ref)
    for case in cases or []:
        point = by_point.get(case["testPointId"])
        if not point:
            warnings.append(f"{case['id']} 未匹配当前计划的测试点")
            continue
        for ref in set(case["requirementRefs"]):
            if ref in items and ref in point["requirementRefs"]:
                items[ref]["cases"].append({"id":case["id"], "title":case["title"]})
            else:
                warnings.append(f"{case['id']} 的 {ref} 无法追溯到同一测试点上的需求")
    line_count = len(source.splitlines())
    for key, item in items.items():
        item["lines"] = locations(item.get("sourceRefs",""),line_count)
        item["questions"] = linked[key]
        item["reasons"] = []
        if item.get("status") != "confirmed":
            item["reasons"].append("T1 未标记为已确认")
        if not item.get("acceptanceCriteria") or item["acceptanceCriteria"] == PLACEHOLDER:
            item["reasons"].append("缺少具体验收判据")
        if linked[key]:
            item["reasons"].append("存在未答澄清问题")
        if not item.get("statement"):
            warnings.append(f"{key} 缺少需求陈述")
    if missing_refs:
        warnings.append("计划引用了未登记的需求：" + "、".join(sorted(missing_refs)))
    return {"items":list(items.values()), "questions":questions, "warnings":warnings,
            "hasPlan":points is not None, "hasCases":cases is not None,
            "source":source, "analysis":text}
