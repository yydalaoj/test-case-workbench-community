"""Server-owned release gates; model exit status is not validation evidence."""

import hashlib
import json
import sys
import uuid
from pathlib import Path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def local_file(run_dir: Path, relative: str) -> Path:
    candidate = run_dir / relative
    root = run_dir.resolve()
    resolved = candidate.resolve()
    if root not in resolved.parents or not resolved.is_file():
        raise ValueError(f"产物不存在或越过运行目录：{relative}")
    return resolved


def object_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"预期 JSON 对象：{path.name}")
    return value


class Gates:
    def __init__(self, run_dir, skill_root, runner):
        self.root = run_dir
        self.skill = skill_root
        self.runner = runner

    def script(self, name, *arguments):
        log = self.root / "logs" / f"server-{name}-{uuid.uuid4().hex}.log"
        result = self.runner([sys.executable, str(self.skill / "scripts" / name),
                              *map(str, arguments)], log)
        if result.returncode != 0:
            raise ValueError(f"{name} 校验失败，详见 {log.relative_to(self.root)}")

    def report(self, name):
        return self.root / "reports" / f"server-{name}-{uuid.uuid4().hex}.json"

    def state(self):
        return object_json(local_file(self.root, ".session_state.json"))

    def inputs(self):
        state = self.state()
        manifest = local_file(self.root, state.get("inputManifest", "context/manifest.json"))
        self.script("validate_inputs.py", "verify", manifest, "--run-id", state["runId"])

    def review(self, kind):
        state = self.state()
        review = state.get("review", {})
        artifacts = state.get("artifacts", {})
        relative = review.get(f"{kind}Review") or artifacts.get(f"{kind}Review") or f"review/{kind}-review.json"
        if not isinstance(relative, str):
            raise ValueError(f"{kind} 评审路径无效")
        report = object_json(local_file(self.root, relative))
        results = report.get("gateResults")
        findings = report.get("findings")
        if (report.get("verdict") != "pass" or not isinstance(results, list) or not results
                or any(not isinstance(r, dict) or r.get("result") != "pass" for r in results)
                or not isinstance(findings, list)
                or any(not isinstance(f, dict) or f.get("severity") in {"critical", "high"} for f in findings)):
            raise ValueError(f"{kind} 质量评审尚未通过")

    def design(self):
        source = local_file(self.root, "design/test-design.md")
        report = self.report("design")
        self.script("validate_design.py", source, "--report", report)
        return report

    def ready(self):
        state = self.state()
        tasks = state.get("taskStatus", {})
        return (state.get("stage") == "awaiting-design-approval"
                and tasks.get("task0") == "completed" and tasks.get("task1") == "completed"
                and tasks.get("task2") in {"completed", "skipped"}
                and tasks.get("task3") in {"completed", "awaiting_user"})

    def approved(self, expected_hash):
        self.inputs()
        design = local_file(self.root, "design/test-design.md")
        approval = self.state().get("review", {}).get("designApproval", {})
        if (not expected_hash or digest(design) != expected_hash
                or approval.get("status") != "approved"
                or approval.get("designSha256") != expected_hash):
            raise ValueError("设计与用户批准版本不一致，必须重新审查")

    def final(self, expected_hash):
        self.approved(expected_hash)
        self.review("design")
        design = self.design()
        cases = local_file(self.root, "output/test-cases.json")
        if object_json(cases).get("generation", {}).get("runId") != self.state().get("runId"):
            raise ValueError("测试用例不属于当前运行")
        case_report = self.report("cases")
        coverage = self.report("coverage")
        self.script("validate_cases.py", cases, "--design", design, "--report", case_report)
        self.script("build_coverage_report.py", design, cases, "--fail-on-gaps", "--output", coverage)
        self.review("case")
        xml = local_file(self.root, "output/test-cases.xml")
        self.script("validate_cases_xml.py", "--xml", xml, "--json", cases,
                    "--xsd", self.skill / "assets/test-cases-xml-v1.xsd")
        # Detect a source changed during the checks.
        if object_json(case_report).get("casesSha256") != digest(cases):
            raise ValueError("校验期间测试用例发生变化")
        self.approved(expected_hash)
