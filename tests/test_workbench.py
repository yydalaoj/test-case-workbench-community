"""Regression tests use an isolated database and never invoke a real model."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "test-case-workbench/backend"))
from fastapi.testclient import TestClient
from fastapi import BackgroundTasks, HTTPException
from app import main as app
from app.gates import Gates, digest
from app.inventory import inventory, locations
from app.model_api import ModelAPIError, ModelAPIPipeline


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="workbench-review-")
        self.root = Path(self.temp.name).resolve()
        self.config = patch.multiple(app, DATA_ROOT=self.root, RUNS_ROOT=self.root / "runs",
                                     DB_PATH=self.root / "workbench.db", SAMPLE_RUN=self.root / "no-demo",
                                     MODEL_SECRET_PATH=self.root / "model-api-key",
                                     resolve_codex_bin=lambda: sys.executable)
        self.config.start()
        self.client = TestClient(app.app, base_url="http://127.0.0.1")
        self.client.__enter__()
        self.run = app.create_run(app.RunCreate(projectId="project-demo", title="登录测试",
                                               requirement="有效凭据可以登录，错误密码五次锁定十五分钟。"))
        self.run_id = self.run["id"]
        self.run_dir = Path(app.get_run_row(self.run_id)["run_dir"])

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.config.stop()
        self.temp.cleanup()

    def seed_design(self):
        shutil.copyfile(app.SKILL_ROOT / "assets/test-design-v1.example.md", self.run_dir / "design/test-design.md")
        report = {"verdict": "pass", "gateResults": [{"gate": "coverage", "result": "pass"}], "findings": []}
        for kind in ("design", "case"):
            (self.run_dir / f"review/{kind}-review.json").write_text(json.dumps(report))
        state_path = self.run_dir / ".session_state.json"
        state = json.loads(state_path.read_text())
        state["taskStatus"].update(task1="completed", task2="skipped", task3="awaiting_user")
        state["stage"] = "awaiting-design-approval"
        state["skipReasons"]["task2"] = "No technical inputs"
        state_path.write_text(json.dumps(state))
        self.assertTrue(app.export_mindmap(self.run_dir, "plan"))
        app.update_run(self.run_id, status="awaiting_user", stage="awaiting-design-approval",
                       artifact_hashes=app.artifact_hashes(self.run_dir))
        return digest(self.run_dir / "design/test-design.md")

    def approve(self):
        sha = self.seed_design()
        background = BackgroundTasks()
        app.approve_design(self.run_id, app.Approval(designSha256=sha), background)
        self.assertEqual(len(background.tasks), 1)
        return sha

    def seed_cases(self):
        cases = json.loads((app.SKILL_ROOT / "assets/test-cases-v1.example.json").read_text())
        cases["generation"]["runId"] = self.run_id
        source = self.run_dir / "output/test-cases.json"
        source.write_text(json.dumps(cases, ensure_ascii=False))
        gates = Gates(self.run_dir, app.SKILL_ROOT, app.run_command)
        gates.script("convert_cases_to_xml.py", "--input", source, "--output", self.run_dir / "output/test-cases.xml")

    def run_fake_model(self, phase="generation"):
        real = app.run_command
        def execute(command, path):
            if len(command) > 1 and command[1] == "exec":
                self.assertEqual(command[command.index("-C") + 1], str(self.run_dir))
                return subprocess.CompletedProcess(command, 0)
            return real(command, path)
        with patch.object(app, "run_command", side_effect=execute):
            app.invoke_codex(self.run_id, phase)

    def test_inventory_independent_of_plan_and_mentions(self):
        text = "# T1\n- requirementId: REQ-BUNDLE\n## Atomic requirements\n" + "".join(
            f"### REQ-{n:03} 原子需求 {n}\n- statement: 原文\n- status: confirmed\n"
            "- acceptanceCriteria: 能读取\n- sourceRefs: SRC-001 L1、3–4\n" for n in range(1,11))
        text += "### REQ-001 重复\n## Risks\n### REQ-999 仅在风险中\n"
        points = [dict(id=f"TP-{n:03}",title="验证",requirementRefs=[f"REQ-{n:03}"]) for n in range(1,9)]
        points[0]["requirementRefs"].append("REQ-999")
        report = inventory(text, "a\nb\nc\nd", points, [
            dict(id="TC-001",title="错误引用",testPointId="TP-001",requirementRefs=["REQ-002"])])
        self.assertEqual(len(report["items"]),10)
        self.assertEqual([r["id"] for r in report["items"] if not r["points"]],["REQ-009","REQ-010"])
        self.assertEqual(report["items"][0]["lines"],[1,3,4])
        self.assertFalse(report["items"][1]["cases"])
        self.assertEqual(len(report["warnings"]),3)
        self.assertEqual(locations("SRC-001 L2-999999999999", 4),[])
        self.assertEqual(locations("SRC-002 L1", 4),[])

    def test_inventory_clarification_formats_and_missing_data(self):
        text = "## Atomic requirements\n" + "".join(
            f"### REQ-{n:03d} 登录检查 {n}\n- statement: 会员登录校验 {n}\n" for n in range(1, 19))
        text += ("## Clarifications\n### CL-001\n- question: 锁定多久？\n- relatedRequirements: REQ-004\n"
                 "### CL-002\n- question: 登录后去向？\n- relatedRequirements: REQ-018\n")
        data = inventory(text, "", None, None)
        self.assertEqual(len(data["items"]),18)
        self.assertEqual(data["items"][3]["questions"],["CL-001"])
        self.assertEqual(data["items"][17]["questions"],["CL-002"])
        self.assertFalse(data["hasPlan"] or data["hasCases"])
        data = inventory("## Atomic requirements\n### REQ-001 登录\n- statement: 登录\n"
                         "- status: confirmed\n- acceptanceCriteria: The behavior is observable and matches the requirement.\n"
                         "## Clarifications\n- CL-001: 哪些格式？", "", None, None)
        self.assertEqual(data["questions"][0]["question"],"哪些格式？")
        self.assertTrue(data["items"][0]["reasons"])
        self.assertEqual(inventory("未识别的 REQ-999", "", None, None)["items"],[])

    def test_inventory_readonly_and_unverified_files(self):
        path = self.run_dir / "analysis/T1-requirement-analysis.md"
        path.write_text("## Atomic requirements\n### REQ-001 登录\n- statement: 登录\n- sourceRefs: SRC-001 L3")
        base = f"/api/runs/{self.run_id}/requirements"
        self.seed_cases()
        self.seed_design()
        before = {p:digest(p) for p in self.run_dir.rglob("*") if p.is_file()}
        response = self.client.get(base)
        self.assertEqual(response.headers["cache-control"], "no-store")
        view = response.json()
        self.assertEqual(view["items"][0]["lines"],[3])
        self.assertTrue(view["hasPlan"])
        self.assertFalse(view["hasCases"])
        self.assertEqual(before,{p:digest(p) for p in self.run_dir.rglob("*") if p.is_file()})
        (self.run_dir/"design/test-design.md").write_text("tampered")
        (self.run_dir/"context/requirement.md").write_text("tampered")
        broken = self.client.get(base).json()
        self.assertFalse(broken["hasPlan"])
        self.assertFalse(broken["source"] or broken["items"][0]["lines"])
        self.assertTrue(broken["warnings"])

    def test_inventory_follows_published_cases(self):
        sha = self.completed_cases()
        (self.run_dir/"analysis/T1-requirement-analysis.md").write_text(
            "## Atomic requirements\n### REQ-001 登录\n- statement: 登录\n### REQ-002 锁定\n- statement: 锁定")
        base = f"/api/runs/{self.run_id}"
        def linked():
            return [r["id"] for r in self.client.get(base+"/requirements").json()["items"][0]["cases"]]
        self.assertEqual(linked(),["TC-001"])
        deleted = self.client.request("DELETE",base+"/cases/TC-001",json={"caseSha256":sha}).json()
        self.assertEqual(linked(),[])
        self.client.post(base+"/cases",json=dict(action="restore",target="TC-001",
                         caseSha256=deleted["caseSha256"],revision=deleted["revision"])).raise_for_status()
        self.assertEqual(linked(),["TC-001"])

    def test_start_is_atomic_and_cannot_start_twice(self):
        def start():
            background = BackgroundTasks()
            try:
                app.execute_run(self.run_id, background)
                return 200, len(background.tasks)
            except HTTPException as exc:
                return exc.status_code, len(background.tasks)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: start(), range(2)))
        self.assertEqual(sorted(results), [(200, 1), (409, 0)])
        self.assertEqual(app.get_run_row(self.run_id)["status"], "running")

    def test_approve_requires_ready_state_and_viewed_version(self):
        url = f"/api/runs/{self.run_id}/approve"
        self.assertEqual(self.client.post(url, json={"designSha256": "0" * 64}).status_code, 409)
        sha = self.seed_design()
        self.assertEqual(self.client.post(url, json={"designSha256": "0" * 64}).status_code, 409)
        self.assertEqual(self.client.post(url, json={}).status_code, 422)
        with patch.object(app, "invoke_codex") as model:
            self.assertEqual(self.client.post(url, json={"designSha256": sha}).status_code, 200)
            self.assertEqual(self.client.post(url, json={"designSha256": sha}).status_code, 409)
            model.assert_called_once()

    def test_changed_input_cannot_be_approved(self):
        sha = self.seed_design()
        (self.run_dir / "context/requirement.md").write_text("changed after analysis")
        response = self.client.post(f"/api/runs/{self.run_id}/approve", json={"designSha256": sha})
        self.assertEqual(response.status_code, 409)

    def test_invalid_review_blocks_approval(self):
        sha = self.seed_design()
        (self.run_dir / "review/design-review.json").write_text('{"verdict":"pass","gateResults":[],"findings":[]}')
        response = self.client.post(f"/api/runs/{self.run_id}/approve", json={"designSha256": sha})
        self.assertEqual(response.status_code, 409)

    def test_zero_exit_with_fake_files_cannot_complete(self):
        self.approve()
        (self.run_dir / "output/test-cases.json").write_text('{}')
        (self.run_dir / "output/test-cases.xml").write_text('<fake/>')
        self.run_fake_model()
        self.assertEqual(app.get_run_row(self.run_id)["status"], "failed")
        self.assertEqual(self.client.get(f"/api/runs/{self.run_id}/download/xml").status_code, 409)

    def test_full_verified_generation_and_tampered_download(self):
        self.approve()
        self.seed_cases()
        self.run_fake_model()
        detail = app.get_run(self.run_id)
        self.assertEqual(detail["status"], "completed", detail["error"])
        self.assertTrue(detail["artifacts"]["has"]["casesXmind"])
        url = f"/api/runs/{self.run_id}/download/xml"
        self.assertEqual(self.client.get(url).status_code, 200)
        (self.run_dir / "output/test-cases.xml").write_text("tampered")
        self.assertEqual(self.client.get(url).status_code, 409)
        self.assertFalse(app.get_run(self.run_id)["artifacts"]["has"]["xml"])

    def completed_cases(self):
        self.approve()
        self.seed_cases()
        self.run_fake_model()
        detail = app.get_run(self.run_id)
        self.assertEqual(detail["status"], "completed", detail["error"])
        return detail["caseSha256"]

    def test_manual_edit_updates_verified_artifacts_and_preserves_original(self):
        sha = self.completed_cases()
        original = (self.run_dir / "output/test-cases.json").read_bytes()
        design_hash = digest(self.run_dir / "design/test-design.md")
        url = f"/api/runs/{self.run_id}/cases/TC-001"
        response = self.client.patch(url, json={"caseSha256": sha, "changes": {
            "title": "人工修改的登录用例", "priority": "P1", "preconditions": ["准备测试账号"],
            "steps": [{"action": "提交测试账号", "expected": "显示首页"}], "testData": {"text": "  keep  ", "count": 2},
        }})
        self.assertEqual(response.status_code, 200, response.text)
        detail = response.json()
        self.assertTrue(detail["manuallyEdited"])
        self.assertNotEqual(detail["caseSha256"], sha)
        self.assertTrue(detail["artifacts"]["coverage"]["coverageComplete"])
        self.assertEqual(detail["artifacts"]["state"]["caseQualityReview"], "requires-human-review")
        self.assertEqual((self.run_dir / "output/test-cases.json").read_bytes(), original)
        self.assertEqual(digest(self.run_dir / "design/test-design.md"), design_hash)
        base = f"/api/runs/{self.run_id}"
        case = self.client.get(base + "/artifacts/json").json()["data"]["testCases"][0]
        self.assertEqual(case["title"], "人工修改的登录用例")
        self.assertEqual(case["testData"], {"text": "  keep  ", "count": 2})
        self.assertIn("显示首页", self.client.get(base + "/download/xml").text)
        self.assertIn("人工修改的登录用例", self.client.get(base + "/artifacts/cases-map").text)
        self.assertEqual(self.client.get(base + "/download/cases-xmind").status_code, 200)
        self.assertEqual(self.client.patch(url, json={"caseSha256": sha, "changes": {"title": "stale"}}).status_code, 409)

    def test_manual_delete_reports_gaps_and_supports_empty_collection(self):
        sha = self.completed_cases()
        base = f"/api/runs/{self.run_id}"
        for case_id, count in (("TC-001", 1), ("TC-002", 0)):
            result = self.client.request("DELETE", f"{base}/cases/{case_id}", json={"caseSha256": sha})
            self.assertEqual(result.status_code, 200, result.text)
            detail = result.json()
            sha = detail["caseSha256"]
            self.assertEqual(detail["artifacts"]["counts"]["cases"], count)
            self.assertFalse(detail["artifacts"]["coverage"]["coverageComplete"])
            self.assertTrue(detail["artifacts"]["has"]["xml"])
            self.assertEqual(self.client.get(base + "/download/cases-xmind").status_code, 200)
        self.assertEqual(self.client.get(base + "/artifacts/json").json()["data"]["testCases"], [])
        self.assertEqual(app.get_run(self.run_id)["artifacts"]["counts"], {"cases": 0, "requirements": 0, "testPoints": 0})
        self.assertEqual(self.client.get(base + "/artifacts/cases-map").json()["data"]["root"]["children"], [])
        self.assertIn("<testCases", self.client.get(base + "/download/xml").text)
        app.init_storage()
        self.assertEqual(app.get_run(self.run_id)["artifacts"]["counts"]["cases"], 0)

    def test_download_responses_are_never_reused_from_browser_cache(self):
        sha = self.completed_cases()
        base = f"/api/runs/{self.run_id}"
        no_store = {"Cache-Control": "no-store"}
        for name in ("xml", "cases-xmind", "plan-xmind"):
            response = self.client.get(f"{base}/download/{name}", params={"v": sha})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertIn("attachment", response.headers["content-disposition"])
        self.assertEqual(self.client.get("/").headers["cache-control"], "no-store")
        edited = self.client.patch(base + "/cases/TC-001", json={"caseSha256": sha, "changes": {
            "title": "缓存回归标题", "steps": [{"action": "缓存回归操作", "expected": "缓存回归预期"}]}}).json()
        deleted = self.client.request("DELETE", base + "/cases/TC-002", json={"caseSha256": edited["caseSha256"]}).json()
        for version in (sha, edited["caseSha256"], deleted["caseSha256"]):
            xml = self.client.get(base + "/download/xml", params={"v": version})
            self.assertIn("缓存回归标题", xml.text)
            self.assertIn("缓存回归操作", xml.text)
            self.assertIn("缓存回归预期", xml.text)
            self.assertNotIn("TC-002", xml.text)
            self.assertEqual(xml.headers["cache-control"], "no-store")
            xmind = self.client.get(base + "/download/cases-xmind", params={"v": version})
            self.assertEqual(xmind.headers["cache-control"], "no-store")
            with zipfile.ZipFile(io.BytesIO(xmind.content)) as archive:
                self.assertIn("缓存回归标题", archive.read("content.json").decode())
                self.assertNotIn("TC-002", archive.read("content.json").decode())
        self.assertEqual(len(self.client.get(base + "/artifacts/json").json()["data"]["testCases"]), 1)
        current = self.run_dir / "case-revisions" / app.get_run_row(self.run_id)["case_revision"]
        (current / "output/test-cases.xml").write_text("tampered")
        # A version parameter never replaces the server-side hash check.
        self.assertEqual(self.client.get(base + "/download/xml", params={"v": deleted["caseSha256"]}).status_code, 409)
        self.assertEqual(self.client.get(base + "/download/xml", params={"v": "0" * 64}).status_code, 409)

    def test_draft_survives_export_failure_and_restart(self):
        sha = self.completed_cases()
        base = f"/api/runs/{self.run_id}"
        data = {"caseSha256": sha, "revision": "original", "action": "edit",
                "target": "TC-001", "changes": {"title": "草稿重新发布"}}
        saved = self.client.put(base + "/draft", json=data).json()
        self.assertEqual(self.client.put(base + "/draft", json=data).status_code, 409)
        endpoint = base + "/draft/" + saved["draftId"] + "/publish"
        command = app.run_command

        def fail_export(args, log):
            if args[1].endswith("export_to_xmind.py"):
                return subprocess.CompletedProcess(args, 1)
            return command(args, log)

        with patch.object(app, "run_command", side_effect=fail_export):
            self.assertEqual(self.client.post(endpoint).status_code, 422)
        app.init_storage()
        detail = app.get_run(self.run_id)
        self.assertEqual(detail["drafts"]["case"], saved)
        self.assertEqual(detail["caseSha256"], sha)
        self.assertNotIn("草稿重新发布", self.client.get(base + "/download/xml").text)
        result = self.client.post(endpoint)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["drafts"], {})
        self.assertIn("草稿重新发布", self.client.get(base + "/download/xml").text)
        self.assertEqual(self.client.post(endpoint).status_code, 409)

    def test_restore_and_review_are_revision_bound(self):
        sha = self.completed_cases()
        base = f"/api/runs/{self.run_id}"
        deleted = self.client.request("DELETE", base + "/cases/TC-001", json={"caseSha256": sha}).json()
        self.assertEqual(deleted["deletedCases"][0]["id"], "TC-001")
        version = {key: deleted[key] for key in ("caseSha256", "revision")}
        review = base + "/review"
        self.assertEqual(self.client.post(review, json=version).status_code, 422)
        gaps = deleted["artifacts"]["coverage"]["gaps"]
        ids = gaps["uncoveredTestPointIds"] + gaps["uncoveredRequirementRefs"]
        decision = dict(version, acceptedGaps=ids, reason="已由专项测试验证")
        result = self.client.post(review, json=decision).json()
        self.assertFalse(result["artifacts"]["coverage"]["coverageComplete"])
        self.assertEqual(result["humanReview"]["status"], "accepted-risk")
        restored = self.client.post(base + "/cases", json=dict(version, action="restore", target="TC-001")).json()
        self.assertEqual(restored["deletedCases"], [])
        self.assertTrue(restored["artifacts"]["coverage"]["coverageComplete"])
        self.assertNotIn("humanReview", restored)
        self.assertEqual(self.client.post(review, json=decision).status_code, 409)
        version = {key: restored[key] for key in ("caseSha256", "revision")}
        self.assertEqual(self.client.post(review, json=version).json()["humanReview"]["status"], "reviewed")
        self.assertEqual(self.client.post(review, json=version).status_code, 409)
        edited = self.client.patch(base + "/cases/TC-001", json={
            "caseSha256": version["caseSha256"], "changes": {"title": "新标题"}}).json()
        self.assertNotIn("humanReview", edited)
        self.assertEqual(edited["artifacts"]["state"]["caseQualityReview"], "requires-human-review")

    def test_create_for_gap_derives_identity_and_trace(self):
        sha = self.completed_cases()
        base = f"/api/runs/{self.run_id}"
        deleted = self.client.request("DELETE", base + "/cases/TC-002", json={"caseSha256": sha}).json()
        changes = {"title": "人工补充", "priority": "P1", "modulePath": ["账户"], "risk": ["high"],
                   "preconditions": [], "tags": [], "testData": {},
                   "steps": [{"action": "连续错误五次", "expected": "账号锁定十五分钟"}]}
        add = {"action": "add", "caseSha256": deleted["caseSha256"], "changes": changes}
        for target in ("TP-404", "TC-001"):
            self.assertEqual(self.client.post(base + "/cases", json=dict(add, target=target)).status_code, 422)
        result = self.client.post(base + "/cases", json=dict(add, target="TP-002"))
        self.assertEqual(result.status_code, 200, result.text)
        self.assertTrue(result.json()["artifacts"]["coverage"]["coverageComplete"])
        item = self.client.get(base + "/artifacts/json").json()["data"]["testCases"][-1]
        self.assertEqual((item["id"], item["requirementRefs"]), ("TC-003", ["REQ-002"]))
        for artifact in ("cases-map", "xml"):
            self.assertIn("人工补充", self.client.get(base + "/artifacts/" + artifact).text)

    def test_revision_rechecks_design_and_requires_new_approval(self):
        self.seed_design()
        path = self.run_dir / "design/test-design.md"
        path.write_text(path.read_text().replace("## Test points",
            "## Design basis\n\n| 状态 | 测试点 |\n|-|-|\n| 旧决策 | TP-099 |\n\n## Test points")
            + "\n## Reverse checks\n\nTP-099 旧反查\n"
            + "\n## Design checks\n\n### 路径统计\n\n两条端到端路径检查身份。\n"
            + "\n## 备注\n\n### 设计检查\n\n旧设计检查结论\n\n### 待确认\n\n保留待确认项\n")
        state_path = self.run_dir / ".session_state.json"
        state = json.loads(state_path.read_text())
        rules = [{"path": "SKILL.md", "sha256": "a"*64, "readAt": app.now()}]
        state["rulesRead"] = rules
        state_path.write_text(json.dumps(state))
        sha = digest(path)
        app.update_run(self.run_id, artifact_hashes=app.artifact_hashes(self.run_dir))
        base = f"/api/runs/{self.run_id}"
        (self.run_dir / "analysis/T1-requirement-analysis.md").write_text("REQ-001 REQ-002")
        points = self.client.get(base).json()["points"]
        points.append(dict(points[0], id="TP-003", title="人工新点", oracle="返回用户首页"))
        saved = self.client.put(base + "/draft", json={"designSha256": sha, "points": points}).json()
        self.assertEqual(self.client.post(base + "/approve", json={"designSha256": sha}).status_code, 409)
        command = app.run_command

        def review(args, log):
            if args[1] == "exec":
                shutil.copyfile(self.run_dir / "review/design-review.json",
                                Path(args[args.index("-C")+1]) / "review/design-review.json")
                return subprocess.CompletedProcess(args, 0)
            return command(args, log)

        with patch.object(app, "run_command", side_effect=review):
            response = self.client.post(base + "/draft/" + saved["draftId"] + "/publish")
        self.assertEqual(response.status_code, 200, response.text)
        child = response.json()["id"]
        revised = app.get_run(child)
        self.assertTrue(revised["canApprove"], revised)
        child_root = Path(app.get_run_row(child)["run_dir"])
        session = revised["artifacts"]["state"]
        self.assertEqual(session["rulesRead"], rules)
        self.assertEqual(session["reusedT1From"], self.run_id)
        self.assertNotIn("designApproval", session["review"])
        self.assertEqual((child_root / "analysis/T1-requirement-analysis.md").read_text(), "REQ-001 REQ-002")
        text = (child_root / "design/test-design.md").read_text()
        self.assertIn(f"- runId: {child}", text)
        self.assertIn(f"- reusedT1From: {self.run_id}", text)
        self.assertIn(digest(self.run_dir / "context/requirement.md"), text)
        self.assertNotIn("TP-099", text)
        self.assertNotIn("两条端到端路径", text)
        self.assertNotIn("旧设计检查结论", text)
        self.assertIn("保留待确认项", text)
        for section in ("Decision table", "Reverse checks", "Coverage matrix"):
            self.assertIn("TP-003", text.split("## " + section)[1].split("\n## ")[0])
        self.assertEqual(json.loads(state_path.read_text()), state)
        self.assertEqual(digest(path), sha)
        self.assertNotEqual(revised["designSha256"], sha)
        self.assertEqual(revised["points"], points)
        self.assertIn("人工新点", self.client.get(f"/api/runs/{child}/artifacts/plan-map").text)
        self.assertEqual(self.client.post(f"/api/runs/{child}/approve", json={"designSha256": sha}).status_code, 409)
        # A second revision still points to the original analysis, not its immediate parent.
        again = f"/api/runs/{child}/draft"
        points[-1]["title"] = "再次修订的测试点"
        draft = self.client.put(again, json={"designSha256": revised["designSha256"], "points": points}).json()
        with patch.object(app, "run_command", side_effect=review):
            response = self.client.post(f"{again}/{draft['draftId']}/publish")
        self.assertEqual(response.status_code, 200, response.text)
        latest = app.get_run(response.json()["id"])
        self.assertTrue(latest["canApprove"])
        self.assertEqual(latest["parent_id"], child)
        self.assertEqual(latest["artifacts"]["state"]["reusedT1From"], self.run_id)
        self.assertEqual(latest["artifacts"]["state"]["rulesRead"], rules)
        self.assertEqual(latest["points"], points)
        self.assertEqual((child_root / "design/test-design.md").read_text(), text)
        self.assertEqual(digest(path), sha)
        app.approve_design(child, app.Approval(designSha256=revised["designSha256"]), BackgroundTasks())
        self.assertEqual(app.get_run_row(child)["approved_design_sha256"], revised["designSha256"])
        self.assertEqual(app.get_run(self.run_id)["designSha256"], sha)

    def test_stale_editor_and_tampered_coverage_cannot_review_or_publish(self):
        sha = self.completed_cases()
        base = f"/api/runs/{self.run_id}"
        data = {"caseSha256": sha, "revision": "original", "action": "edit", "target": "TC-001",
                "changes": {"title": "窗口 A"}}
        editor = self.client.put(base + "/draft", json=data).json()
        replaced = self.client.put(base + "/draft", json=dict(editor, changes={"title": "窗口 B"})).json()
        self.assertNotEqual(editor["draftId"], replaced["draftId"])
        self.assertEqual(self.client.put(base + "/draft", json=editor).status_code, 409)
        self.assertEqual(self.client.delete(base + "/draft/" + editor["draftId"]).status_code, 409)
        self.assertEqual(self.client.post(base + "/cases", json=data).status_code, 409)
        result = self.client.post(base + "/draft/" + replaced["draftId"] + "/publish").json()
        self.assertEqual(self.client.put(base + "/draft", json=data).status_code, 409)
        for name in ("cases-map", "json"):
            artifact = self.client.get(base + "/artifacts/" + name).json()
            self.assertEqual(artifact["revision"], result["revision"])
        report = app.current_case_root(app.get_run_row(self.run_id)) / "reports/coverage.json"
        report.write_text("{}")
        self.assertIsNone(app.get_run(self.run_id)["artifacts"]["coverage"])
        version = {key: result[key] for key in ("caseSha256", "revision")}
        self.assertEqual(self.client.post(base + "/review", json=version).status_code, 409)

    def test_completed_plan_rejected_review_keeps_original_and_draft(self):
        sha = self.completed_cases()
        base = f"/api/runs/{self.run_id}"
        (self.run_dir / "analysis/T1-requirement-analysis.md").write_text("REQ-001 REQ-002")
        old = app.get_run(self.run_id)
        payload = {"designSha256": old["designSha256"], "points": old["points"]}
        payload["points"][0]["oracle"] = "修订后回读正文"
        saved = self.client.put(base + "/draft", json=payload).json()
        command = app.run_command

        def reject(args, log):
            if args[1] == "exec":
                return subprocess.CompletedProcess(args, 1)
            return command(args, log)

        with patch.object(app, "run_command", side_effect=reject):
            child = self.client.post(base + "/draft/" + saved["draftId"] + "/publish").json()
        result = app.get_run(child["id"])
        self.assertFalse(result["canApprove"])
        self.assertEqual(result["status"], "failed")
        self.assertIsNone(app.get_run_row(child["id"])["approved_design_sha256"])
        current = app.get_run(self.run_id)
        self.assertEqual(current["caseSha256"], sha)
        self.assertEqual(current["drafts"]["plan"], saved)
        self.assertEqual(current["status"], "completed")
        self.assertEqual(self.client.delete(base + "/draft/" + saved["draftId"]).json()["drafts"], {})

    def test_invalid_manual_edit_does_not_publish_partial_revision(self):
        sha = self.completed_cases()
        url = f"/api/runs/{self.run_id}/cases/TC-001"
        for changes in ({"id": "TC-999"}, {"steps": []}, {"title": ""}, {"priority": "bad"}):
            response = self.client.patch(url, json={"caseSha256": sha, "changes": changes})
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(app.get_run(self.run_id)["caseSha256"], sha)
        self.assertFalse(app.get_run(self.run_id)["manuallyEdited"])
        self.assertEqual(self.client.get(f"/api/runs/{self.run_id}/download/xml").status_code, 200)

    def test_manual_edit_rejects_unfinished_run(self):
        url = f"/api/runs/{self.run_id}/cases/TC-001"
        self.assertEqual(self.client.patch(url, json={"caseSha256": "a"*64, "changes": {"title": "new"}}).status_code, 409)

    def test_cases_map_titles_shared_test_point_groups_from_the_design(self):
        self.seed_design()
        cases = json.loads((app.SKILL_ROOT / "assets/test-cases-v1.example.json").read_text())
        first = cases["testCases"][0]
        cases["testCases"].append(dict(first, id="TC-003", title="记住账号后再次登录"))
        output = self.run_dir / "output"
        output.mkdir(exist_ok=True)
        (output / "test-cases.json").write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
        self.assertTrue(app.export_mindmap(self.run_dir, "cases"))
        group = json.loads((output / "test-cases.mindmap.json").read_text())["root"]["children"][0]["children"][0]
        self.assertEqual((group["kind"], group["title"]), ("test-point", "TP-001 有效凭据登录成功"))
        self.assertEqual(len(group["children"]), 2)

    def test_lossy_xml_cannot_complete(self):
        self.approve()
        self.seed_cases()
        xml = self.run_dir / "output/test-cases.xml"
        xml.write_text(xml.read_text().replace("有效账号和密码登录成功", "错误的标题"))
        self.run_fake_model()
        self.assertEqual(app.get_run_row(self.run_id)["status"], "failed")
        self.assertIn("validate_cases_xml", app.get_run_row(self.run_id)["error"])

    def test_design_edit_invalidates_approval(self):
        self.approve()
        design = self.run_dir / "design/test-design.md"
        design.write_text(design.read_text() + "\nchanged\n")
        self.run_fake_model()
        self.assertEqual(app.get_run_row(self.run_id)["status"], "failed")
        self.assertIn("批准版本", app.get_run_row(self.run_id)["error"])

    def test_exception_and_restart_do_not_leave_running(self):
        app.update_run(self.run_id, status="running")
        with patch.object(app, "_invoke_codex", side_effect=subprocess.TimeoutExpired("codex", 1)):
            app.invoke_codex(self.run_id, "analysis")
        self.assertEqual(app.get_run_row(self.run_id)["status"], "failed")
        app.update_run(self.run_id, status="running")
        app.init_storage()
        self.assertEqual(app.get_run_row(self.run_id)["status"], "failed")
        self.assertIn("重启", app.get_run_row(self.run_id)["error"])

    def test_legacy_pending_plan_is_revalidated_without_approval(self):
        self.seed_design()
        app.update_run(self.run_id, artifact_hashes=None)
        app.startup()
        detail = app.get_run(self.run_id)
        self.assertTrue(detail["canApprove"])
        self.assertIsNone(app.get_run_row(self.run_id)["approved_design_sha256"])

    def test_awaiting_input_does_not_offer_approval(self):
        self.seed_design()
        state_path = self.run_dir / ".session_state.json"
        state = json.loads(state_path.read_text())
        state["stage"] = "awaiting-input"
        state_path.write_text(json.dumps(state))
        self.run_fake_model("analysis")
        self.assertEqual(app.get_run(self.run_id)["stage"], "awaiting-input")
        self.assertFalse(app.get_run(self.run_id)["canApprove"])

    def test_blank_input_and_unsupported_engine_rejected(self):
        self.assertEqual(self.client.post("/api/projects", json={"name": "  "}).status_code, 422)
        payload = {"projectId": "project-demo", "title": "  ", "requirement": " " * 20}
        self.assertEqual(self.client.post("/api/runs", json=payload).status_code, 422)
        payload.update(title="test", requirement="valid requirement text", engine="demo")
        self.assertEqual(self.client.post("/api/runs", json=payload).status_code, 422)

    def test_model_api_settings_are_masked_and_snapshotted_per_run(self):
        response = self.client.put("/api/settings/model", json={
            "baseUrl": "http://127.0.0.1:11434/v1", "model": "local-model",
            "apiKey": "secret-value", "requiresApiKey": True,
        })
        self.assertEqual(response.status_code, 200, response.text)
        settings = response.json()
        self.assertTrue(settings["hasApiKey"])
        self.assertNotIn("apiKey", settings)
        self.assertEqual(app.MODEL_SECRET_PATH.stat().st_mode & 0o777, 0o600)
        created = self.client.post("/api/runs", json={
            "projectId": "project-demo", "title": "模型 API 运行",
            "requirement": "用户可以使用模型 API 生成测试用例。", "engine": "model-api",
        })
        self.assertEqual(created.status_code, 200, created.text)
        self.assertNotIn("engine_config", created.json())
        self.assertNotIn("run_dir", created.json())
        row = app.get_run_row(created.json()["id"])
        snapshot = json.loads(row["engine_config"])
        self.assertEqual(snapshot["model"], "local-model")
        self.assertNotIn("apiKey", snapshot)

    def test_model_api_run_uses_provider_neutral_dispatch(self):
        self.client.put("/api/settings/model", json={
            "baseUrl": "http://127.0.0.1:11434/v1", "model": "local-model",
            "requiresApiKey": False,
        })
        created = self.client.post("/api/runs", json={
            "projectId": "project-demo", "title": "模型 API 运行",
            "requirement": "用户可以生成并审查测试计划。", "engine": "model-api",
        }).json()
        with patch.object(app, "invoke_model_api") as model:
            response = self.client.post(f"/api/runs/{created['id']}/execute")
            self.assertEqual(response.status_code, 200, response.text)
            model.assert_called_once_with(created["id"], "analysis")

    def test_model_connection_can_be_tested_without_saving_secret(self):
        with patch.object(app.OpenAICompatibleClient, "test", return_value={"ok": True, "model": "mock"}):
            response = self.client.post("/api/settings/model/test", json={
                "baseUrl": "https://example.test/v1", "model": "mock",
                "apiKey": "temporary", "requiresApiKey": True,
            })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(app.MODEL_SECRET_PATH.exists())

    def test_qoder_default_is_local_and_never_falls_back(self):
        body = {"projectId": "project-demo", "title": "Qoder", "requirement": "用户可以查看有效的测试计划。"}
        with patch.object(app.qoder, "executable", return_value="/bin/qodercli"):
            with patch.object(app.qoder, "_call", return_value={"logged_in": True}):
                self.assertEqual(self.client.put("/api/settings/engine", json={"engine": "qoder"}).status_code, 200)
            self.assertEqual(self.client.get("/api/health").json()["defaultEngine"], "qoder")
            created = self.client.post("/api/runs", json=body).json()
            self.assertEqual(created["engine"], "qoder")
            self.assertEqual(app.get_run(self.run_id)["engine"], "codex")
            self.assertEqual(self.client.post("/api/runs", json=dict(body, engine="codex")).json()["engine"], "codex")
            with patch.object(app.qoder, "_call", return_value={"logged_in": False}):
                self.assertEqual(self.client.post("/api/runs/"+created["id"]+"/execute").status_code, 409)
                self.assertEqual(app.get_run(created["id"])["status"], "draft")
        with patch.object(app.qoder, "executable", return_value=None):
            self.assertEqual(self.client.post("/api/runs", json=body).status_code, 409)

    def test_qoder_uses_stdin_and_disables_tools_and_session_history(self):
        result = subprocess.CompletedProcess([], 0, json.dumps({"result": '```json\n{"ok":true}\n```'}), "")
        with patch.object(app.qoder, "executable", return_value="/bin/qodercli"), \
                patch.object(app.qoder.subprocess, "run", return_value=result) as call:
            client = app.qoder.QoderClient()
            self.assertEqual(client.complete_json("JSON only", "private requirement"), {"ok": True})
            args = call.call_args.args[0]
            self.assertNotIn("private requirement", args)
            self.assertEqual(call.call_args.kwargs["input"], "private requirement")
            self.assertEqual(args[args.index("--tools")+1], "")
            self.assertIn("--strict-mcp-config", args)
            self.assertIn("--no-session-persistence", args)
            result.stdout = '{"is_error":true,"result":"private requirement"}'
            with self.assertRaisesRegex(app.ModelAPIError, "Qoder 未完成"):
                client.complete_json("JSON only", "private requirement")

    def test_model_api_pipeline_reaches_verified_outputs(self):
        self.check_model_pipeline("model-api", app.OpenAICompatibleClient)

    @patch.object(app.qoder, "executable", return_value="/bin/qodercli")
    @patch.object(app.qoder, "check_login", return_value=None)
    def test_qoder_pipeline_reaches_verified_outputs(self, *_):
        self.check_model_pipeline("qoder", app.qoder.QoderClient)

    def check_model_pipeline(self, engine, client):
        self.client.put("/api/settings/model", json={
            "baseUrl": "http://127.0.0.1:11434/v1", "model": "local-model",
            "requiresApiKey": False,
        })
        created = self.client.post("/api/runs", json={
            "projectId": "project-demo", "title": "模型 API 端到端",
            "requirement": "有效账号可以成功登录系统。", "engine": engine,
        }).json()
        run_id = created["id"]
        analysis = {
            "requirementId": "LOGIN-001", "title": "登录需求",
            "goals": ["验证有效账号登录"], "inScope": ["有效账号登录"],
            "outOfScope": [],
            "atomicRequirements": [{
                "id": "REQ-001", "title": "有效登录", "statement": "有效账号可以登录",
                "acceptanceCriteria": "提交有效凭据后进入首页", "rolesAndStates": "用户；未登录到已登录",
                "risk": "high",
            }],
            "dependencies": [], "clarifications": [], "risks": [],
            "scopeSummary": {"inScope": "有效登录", "outOfScope": "未定义行为", "mainRisks": "主路径失败"},
            "testPoints": [{
                "id": "TP-001", "title": "有效账号登录成功", "requirementRefs": ["REQ-001"],
                "modulePath": ["账户", "登录"], "testTypes": ["functional"], "methods": ["scenario"],
                "layer": "integration", "risk": "high", "preconditions": ["账号有效"],
                "oracle": "登录成功并进入首页", "exclusions": [],
            }],
            "exclusions": [], "openIssues": [],
        }
        passed_review = {"verdict": "pass", "gateResults": [{"gate": "coverage", "result": "pass", "evidence": ["REQ-001 -> TP-001"]}], "findings": [], "residualRisks": []}
        with patch.object(client, "complete_json", side_effect=[analysis, passed_review]):
            app.invoke_run(run_id, "analysis")
        detail = app.get_run(run_id)
        self.assertTrue(detail["canApprove"], detail.get("error"))
        background = BackgroundTasks()
        app.approve_design(run_id, app.Approval(designSha256=detail["designSha256"]), background)
        cases = {
            "schemaVersion": "1.0", "requirement": {"id": "LOGIN-001", "title": "登录需求"},
            "generation": {"runId": "will-be-replaced", "designVersion": "0" * 64},
            "testCases": [{
                "id": "TC-001", "testPointId": "TP-001", "title": "有效账号登录成功",
                "requirementRefs": ["REQ-001"], "modulePath": ["账户", "登录"],
                "priority": "P0", "risk": ["high"], "preconditions": ["账号有效"],
                "steps": [{"action": "提交有效账号和密码", "expected": "登录成功并进入首页"}],
                "testData": {"account": "valid-user"}, "tags": ["functional"],
            }],
        }
        case_review = dict(passed_review)
        case_review["scores"] = {key: 4 for key in ("coverage", "fidelity", "executability", "observability", "boundaryQuality", "density", "maintainability")}
        with patch.object(client, "complete_json", side_effect=[cases, case_review]) as model:
            app.invoke_run(run_id, "generation")
        generation_prompt = model.call_args_list[0].args[1]
        guide = app.SKILL_ROOT / "references/test-case-generation.md"
        self.assertIn(guide.read_text(encoding="utf-8"), generation_prompt)
        completed = app.get_run(run_id)
        self.assertEqual(completed["status"], "completed", completed.get("error"))
        self.assertTrue(completed["artifacts"]["has"]["xml"])
        self.assertTrue(completed["artifacts"]["has"]["casesXmind"])

    def test_external_origin_and_unknown_api_rejected(self):
        response = self.client.post(f"/api/runs/{self.run_id}/execute", headers={"origin": "https://example.org"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/not-found").status_code, 404)

    def test_windows_key_write_does_not_require_fchmod(self):
        with patch.object(app.os, "name", "nt"), patch.object(app.os, "fchmod", create=True, side_effect=AssertionError("Unix only")):
            app.write_model_api_key("smoke-key")
        self.assertEqual(app.read_model_api_key(), "smoke-key")
        self.assertEqual(list(self.root.glob(".model-api-key-*")), [])

    def test_runtime_stop_requires_token_and_refuses_running_jobs(self):
        from unittest.mock import Mock
        stop = Mock()
        with patch.object(app.app.state, "management_token", "local-secret", create=True), \
                patch.object(app.app.state, "request_shutdown", stop, create=True):
            self.assertEqual(self.client.post("/api/runtime/stop").status_code, 403)
            app.update_run(self.run_id, status="running")
            headers = {"x-workbench-token": "local-secret"}
            self.assertEqual(self.client.post("/api/runtime/stop", headers=headers).status_code, 409)
            stop.assert_not_called()
            app.update_run(self.run_id, status="completed")
            self.assertEqual(self.client.post("/api/runtime/stop", headers=headers).status_code, 200)
            stop.assert_called_once()

    def test_symlink_artifact_cannot_expose_outside_file(self):
        outside = self.root / "private.md"
        outside.write_text("private")
        (self.run_dir / "analysis/T1-requirement-analysis.md").symlink_to(outside)
        self.assertEqual(self.client.get(f"/api/runs/{self.run_id}/artifacts/requirement").status_code, 404)

    def test_latest_attempt_is_numeric(self):
        for n in (9, 10):
            (self.run_dir / f"reports/coverage-attempt-{n}.json").write_text('{}')
        self.assertEqual(app.first_existing(self.run_dir, ["reports/coverage-attempt-*.json"]).name, "coverage-attempt-10.json")

    def test_partial_or_malformed_outputs_do_not_break_polling(self):
        (self.run_dir / "analysis/T1-requirement-analysis.md").write_bytes(b"\xff")
        (self.run_dir / ".session_state.json").write_text('{"taskStatus":null}')
        (self.run_dir / "output/test-cases.json").write_text('{"testCases":[{"testPointId":[],"requirementRefs":null}]}')
        self.assertEqual(self.client.get(f"/api/runs/{self.run_id}").status_code, 200)

    def test_runtime_error_is_terminal(self):
        app.update_run(self.run_id, status="running")
        with patch.object(app, "_invoke_codex", side_effect=OSError("process launch failed")):
            app.invoke_codex(self.run_id, "analysis")
        self.assertEqual(app.get_run_row(self.run_id)["status"], "failed")

    def test_missing_codex_cannot_leave_an_orphan_draft(self):
        with patch.object(app, "resolve_codex_bin", return_value="/nonexistent/codex"):
            response = self.client.post("/api/runs", json={
                "projectId": "project-demo", "title": "缺少 Codex", "requirement": "有效账号可以登录系统。", "engine": "codex",
            })
        self.assertEqual(response.status_code, 409)
        self.assertEqual([item["id"] for item in self.client.get("/api/runs").json()], [self.run_id])
        created = self.client.post("/api/projects", json={"name": "新项目"})
        with patch.object(app, "resolve_codex_bin", return_value="/nonexistent/codex"):
            self.assertFalse(self.client.get("/api/health").json()["codexAvailable"])
        self.assertEqual(created.status_code, 200)

    def test_unverified_artifacts_do_not_publish_counts(self):
        sha = self.approve()
        self.seed_cases()
        self.run_fake_model()
        self.assertEqual(app.get_run(self.run_id)["artifacts"]["counts"]["cases"] > 0, True)
        (self.run_dir / "analysis/T1-requirement-analysis.md").write_text("### REQ-001 有效登录\n")
        (self.run_dir / "output/test-cases.json").write_text('{"testCases":[{"id":"TC-001","testPointId":"TP-001","requirementRefs":["REQ-001"]}]}')
        (self.run_dir / "design/test-design.md").write_text("### TP-001 改动\n")
        counts = app.get_run(self.run_id)["artifacts"]["counts"]
        self.assertEqual((counts["cases"], counts["testPoints"], counts["requirements"]), (0, 0, 1))

    def test_failed_run_exposes_blocking_findings_and_errors(self):
        review = {"verdict": "fail", "gateResults": [], "findings": [
            {"id": "SR-001", "severity": "high", "status": "open", "description": "缺少边界用例"},
            {"id": "SR-002", "severity": "low", "status": "open", "description": "措辞建议"},
        ], "conclusion": "需补充"}
        (self.run_dir / "review/design-review.json").write_text(json.dumps(review))
        (self.run_dir / "reports/model-api-design-1.json").write_text(json.dumps({"ok": False, "errors": [{"code": "x", "message": "TP-1 不是合法 ID"}]}))
        (self.run_dir / "reports/model-api-design-2.json").write_text(json.dumps({"ok": True, "errors": []}))
        app.update_run(self.run_id, status="running")
        with patch.object(app, "_invoke_model_api", side_effect=ModelAPIError("design 质量评审尚未通过")):
            app.invoke_model_api(self.run_id, "analysis")
        messages = [event["message"] for event in app.get_run(self.run_id)["events"]]
        self.assertTrue(any("设计评审 SR-001 [high]" in m and "缺少边界用例" in m for m in messages))
        self.assertIn("未通过项：model-api-design-1.json：TP-1 不是合法 ID", messages)
        self.assertFalse(any("SR-002" in message for message in messages))

    def test_failure_details_prioritize_open_findings_then_fall_back(self):
        report = self.run_dir / "review/design-review.json"
        findings = [{"id": "fixed", "severity": "critical", "status": "fixed"},
                    {"id": "DR-005", "severity": "low", "title": "来源"},
                    {"id": "DR-003", "targetId": "TP-014", "severity": "medium",
                     "message": "缺少决策行", "description": "old", "suggestedFix": "补充 Excel"},
                    {"id": "DR-004", "severity": "high", "message": "未覆盖"}]
        def details():
            report.write_text(json.dumps({"verdict": "needs_fix", "findings": findings}))
            return app.failure_details(self.run_dir)
        self.assertEqual(len(details()), 1)
        self.assertIn("DR-004", details()[0])
        findings.pop()
        self.assertIn("DR-003 [medium] TP-014 缺少决策行；建议：补充 Excel", details()[0])
        self.assertIn("来源", details()[1])
        findings.pop()
        self.assertIn("DR-005", details()[0])

    def test_retry_does_not_skip_case_review(self):
        sha = self.approve()
        self.seed_cases()
        (self.run_dir / "review/case-review.json").unlink()
        app.update_run(self.run_id, status="failed")
        with patch.object(app, "invoke_run", side_effect=lambda *_: self.run_fake_model()):
            response = self.client.post(f"/api/runs/{self.run_id}/retry-generation", json={"designSha256": sha})
        self.assertEqual(response.status_code, 200)
        detail = app.get_run(self.run_id)
        self.assertEqual(detail["status"], "failed")
        self.assertTrue(detail["canRetryGeneration"])
        self.assertFalse(detail["artifacts"]["has"]["json"])
        self.assertIn("case-review.json", detail["error"])

    def test_codex_error_tail_and_safe_generation_resume(self):
        sha = self.approve()
        self.seed_cases()
        route = f"/api/runs/{self.run_id}/retry-generation"
        body = {"designSha256": sha}
        cases_path = self.run_dir / "output/test-cases.json"
        before = digest(cases_path)
        command = app.run_command
        def fail(args, log):
            if args[1] == "exec":
                log.write_text("x"*70000 + '\n{"type":"turn.failed","error":{"message":"usage limit"}}\nWARN shutdown\n')
                return subprocess.CompletedProcess(args, 1)
            return command(args, log)
        with patch.object(app, "run_command", side_effect=fail):
            app.invoke_codex(self.run_id, "generation")
        failed = app.get_run(self.run_id)
        self.assertTrue(failed["canRetryGeneration"])
        self.assertIn("usage limit", failed["error"])
        self.assertIn("usage limit", failed["events"][0]["message"])
        self.assertEqual(failed["artifacts"]["counts"]["cases"], 0)
        self.assertEqual(self.client.post(route, json={"designSha256": "0"*64}).status_code, 409)
        with patch.object(app, "invoke_run") as run:
            self.assertEqual(self.client.post(route, json=body).status_code, 200)
            self.assertEqual(self.client.post(route, json=body).status_code, 409)
            run.assert_called_once_with(self.run_id, "generation")
        self.assertEqual(digest(cases_path), before)
        self.run_fake_model()
        self.assertEqual(app.get_run(self.run_id)["status"], "completed")
        self.assertEqual(self.client.post(route, json=body).status_code, 409)

    def test_retry_rejects_wrong_phase_tampered_input_or_revoked_approval(self):
        sha = self.approve()
        route = f"/api/runs/{self.run_id}/retry-generation"
        def reject():
            self.assertEqual(self.client.post(route, json={"designSha256": sha}).status_code, 409)
        with patch.object(app, "invoke_run") as run:
            app.update_run(self.run_id, status="failed", stage="analysis")
            reject()
            app.update_run(self.run_id, stage="generation")
            for name in ("design/test-design.md", "context/requirement.md", ".session_state.json"):
                path = self.run_dir / name
                data = path.read_bytes()
                path.write_text("{}")
                reject()
                path.write_bytes(data)
            run.assert_not_called()

    def test_codex_error_fallback_does_not_echo_raw_logs(self):
        log = self.run_dir / "logs/test.jsonl"
        log.write_text('malformed\n{"type":"item.completed","message":"not an error"}')
        self.assertEqual(app.codex_failure(log, 3), "Codex 执行失败，退出码 3")
        log.write_text('{"type":"error","message":"quota exceeded"}\nextra')
        self.assertIn("quota exceeded", app.codex_failure(log, 1))

    def test_model_ids_are_normalized_consistently(self):
        self.client.put("/api/settings/model", json={
            "baseUrl": "http://127.0.0.1:11434/v1", "model": "local-model", "requiresApiKey": False,
        })
        created = self.client.post("/api/runs", json={
            "projectId": "project-demo", "title": "短编号", "requirement": "有效账号可以成功登录系统。", "engine": "model-api",
        }).json()
        analysis = {
            "requirementId": "LOGIN", "title": "登录需求", "goals": [], "inScope": [], "outOfScope": [],
            "atomicRequirements": [
                {"id": "REQ-1", "title": "有效登录", "statement": "有效账号可以登录", "acceptanceCriteria": "进入首页", "risk": "high"},
                {"id": "LOGIN-2", "title": "锁定", "statement": "错误密码五次锁定", "acceptanceCriteria": "提示锁定", "risk": "medium"},
                {"id": "req_02", "title": "重复编号", "statement": "登录状态保持", "acceptanceCriteria": "保持登录", "risk": "low"},
            ],
            "clarifications": [],
            "testPoints": [
                {"id": "TP-1", "title": "有效账号登录成功", "requirementRefs": ["req-01"], "testTypes": ["functional"], "methods": ["scenario"], "layer": "integration", "risk": "high", "preconditions": ["账号有效"], "oracle": "进入首页", "exclusions": []},
                {"id": "TP-LOGIN-01", "title": "错误密码锁定", "requirementRefs": ["LOGIN-2"], "testTypes": ["functional"], "methods": ["scenario"], "layer": "integration", "risk": "medium", "preconditions": ["账号有效"], "oracle": "提示锁定", "exclusions": []},
                {"id": "tp_03", "title": "登录状态保持", "requirementRefs": ["REQ-2"], "testTypes": ["functional"], "methods": ["scenario"], "layer": "integration", "risk": "low", "preconditions": ["已登录"], "oracle": "保持登录", "exclusions": []},
            ],
            "exclusions": [{"item": "第三方登录", "reason": "未提供", "requirementRefs": ["req_02"]},
                           {"item": "兼容性", "reason": "未要求", "requirementRefs": []}],
            "openIssues": [],
        }
        passed = {"verdict": "pass", "gateResults": [{"gate": "coverage", "result": "pass"}], "findings": []}
        with patch.object(app.OpenAICompatibleClient, "complete_json", side_effect=[analysis, passed]):
            app.invoke_model_api(created["id"], "analysis")
        detail = app.get_run(created["id"])
        self.assertTrue(detail["canApprove"], detail.get("error"))
        design = (self.run_dir_for(created["id"]) / "design/test-design.md").read_text(encoding="utf-8")
        requirement = (self.run_dir_for(created["id"]) / "analysis/T1-requirement-analysis.md").read_text(encoding="utf-8")
        for header in ("### REQ-001 有效登录", "### REQ-003 锁定", "### REQ-002 重复编号"):
            self.assertIn(header, requirement)
        for header in ("### TP-001 有效账号登录成功", "### TP-002 错误密码锁定", "### TP-003 登录状态保持"):
            self.assertIn(header, design)
        self.assertIn("- requirementRefs: REQ-001", design)
        self.assertIn("- requirementRefs: REQ-002", design)
        self.assertIn("| REQ-003 | TP-002 |", design)
        self.assertIn("| REQ-002 | TP-003 |", design)
        self.assertIn("`REQ-002`", design)
        self.assertIn("| 兼容性 | 未要求 | 无具体引用 |", design)
        self.assertNotIn("`N/A`", design)

    def test_model_id_allocation_reserves_later_explicit_ids(self):
        for prefix in ("REQ", "TP"):
            with self.subTest(prefix=prefix):
                valid = f"{prefix}-001"
                scheme, allocated = ModelAPIPipeline._ids(prefix, [{"id": "Login"}, {"id": valid}])
                self.assertEqual(allocated, [f"{prefix}-002", valid])
                self.assertEqual(scheme.resolve(["Login", valid]), allocated)
                self.assertEqual(scheme.resolve([f"{prefix.lower()}_1"]), [valid])
                with self.assertRaisesRegex(ModelAPIError, "UNKNOWN"):
                    scheme.resolve([valid, "UNKNOWN"])
                # Generated IDs must not accidentally turn a dangling raw reference into a valid one.
                with self.assertRaisesRegex(ModelAPIError, f"{prefix}-002"):
                    scheme.resolve([f"{prefix}-002"])

    def test_model_id_allocation_rejects_ambiguous_aliases(self):
        for rows in ([{"id": "REQ-001"}, {"id": "req_1"}],
                     [{"id": "Login"}, {"id": "login"}]):
            with self.assertRaisesRegex(ModelAPIError, "重复"):
                ModelAPIPipeline._ids("REQ", rows)

    def test_test_point_without_known_requirement_fails_clearly(self):
        self.client.put("/api/settings/model", json={
            "baseUrl": "http://127.0.0.1:11434/v1", "model": "local-model", "requiresApiKey": False,
        })
        created = self.client.post("/api/runs", json={
            "projectId": "project-demo", "title": "悬空引用", "requirement": "有效账号可以成功登录系统。", "engine": "model-api",
        }).json()
        analysis = {
            "atomicRequirements": [{"id": "REQ-001", "title": "有效登录", "statement": "有效账号可以登录"}],
            "clarifications": [],
            "testPoints": [{"id": "TP-001", "title": "有效账号登录成功", "requirementRefs": ["REQ-001", "REQ-009"], "testTypes": ["functional"], "methods": ["scenario"], "layer": "integration", "risk": "high", "preconditions": ["账号有效"], "oracle": "进入首页", "exclusions": []}],
        }
        with patch.object(app.OpenAICompatibleClient, "complete_json", return_value=analysis):
            app.invoke_model_api(created["id"], "analysis")
        error = app.get_run_row(created["id"])["error"]
        self.assertIn("TP-001", error)
        self.assertIn("REQ-009", error)

    def run_dir_for(self, run_id):
        return Path(app.get_run_row(run_id)["run_dir"])


class CodexResolutionTests(unittest.TestCase):
    """Runs without the WorkbenchTests stub that pins Codex to the test interpreter."""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="workbench-codex-")
        self.addCleanup(self.temp.cleanup)

    def test_codex_bin_is_resolved_for_gui_processes_and_later_installs(self):
        home = Path(self.temp.name) / "home"
        (home / ".npm-global" / "bin").mkdir(parents=True)
        (home / ".npm-global" / "bin" / "codex").write_text("#!/bin/sh\n")
        (home / ".npm-global" / "bin" / "codex").chmod(0o755)
        access = os.access
        with patch.dict(os.environ, {"CODEX_BIN": "", "PATH": os.defpath}), patch.object(app.Path, "home", return_value=home), \
                patch.object(app.shutil, "which", return_value=None), \
                patch.object(app.os, "access", side_effect=lambda path, mode: home in Path(path).parents and access(path, mode)):
            self.assertEqual(app.resolve_codex_bin(), str(home / ".npm-global" / "bin" / "codex"))
            self.assertTrue(app.codex_available())
            (home / ".npm-global" / "bin" / "codex").unlink()
            self.assertFalse(app.codex_available())
            with patch.object(app.shutil, "which", return_value="/opt/homebrew/bin/codex"):
                self.assertEqual(app.resolve_codex_bin(), "/opt/homebrew/bin/codex")
            with patch.dict(os.environ, {"CODEX_BIN": "/custom/codex"}):
                self.assertEqual(app.resolve_codex_bin(), "/custom/codex")



if __name__ == "__main__":
    unittest.main()
