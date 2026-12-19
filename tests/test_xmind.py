import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "outputs/generate-test-cases"


class XMindTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="xmind-review-")
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / "cases.json"
        self.content = (SKILL / "assets/test-cases-v1.example.json").read_bytes()
        self.source.write_bytes(self.content)
        self.xmind = self.root / "cases.xmind"
        self.tree = self.root / "tree.json"

    def tearDown(self):
        self.temp.cleanup()

    def export(self, output=None, tree=None):
        return subprocess.run([sys.executable, str(SKILL / "scripts/export_to_xmind.py"), "cases",
                               "--input", str(self.source), "--output-xmind", str(output or self.xmind),
                               "--output-tree", str(tree or self.tree)], capture_output=True, text=True)

    def test_source_and_each_output_must_differ(self):
        for output, tree in ((self.source, self.tree), (self.xmind, self.source), (self.xmind, self.xmind)):
            with self.subTest(output=output, tree=tree):
                self.assertNotEqual(self.export(output, tree).returncode, 0)
                self.assertEqual(self.source.read_bytes(), self.content)

    def test_hardlink_and_symlink_cannot_overwrite_source(self):
        os.link(self.source, self.xmind)
        self.assertNotEqual(self.export().returncode, 0)
        self.assertEqual(self.source.read_bytes(), self.content)
        link = self.root / "symlink.json"
        link.symlink_to(self.source)
        self.assertNotEqual(self.export(self.root / "new.xmind", link).returncode, 0)

    def test_invalid_cases_fail_without_creating_output(self):
        self.source.write_text('{"testCases":[42]}')
        self.assertNotEqual(self.export().returncode, 0)
        self.assertFalse(self.xmind.exists())

    def test_data_and_traceability_are_in_workbook(self):
        result = self.export()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with zipfile.ZipFile(self.xmind) as archive:
            content = archive.read("content.json").decode()
            self.assertIn("failureThreshold：5", content)
            self.assertIn("lockDurationMinutes：15", content)
            self.assertIn("VALID_PASSWORD", content)
        self.assertEqual(json.loads(self.tree.read_text())["root"]["meta"]["caseCount"], 2)

    def test_test_data_preserves_spaces_and_value_types(self):
        data = json.loads(self.source.read_text())
        data["testCases"][0]["testData"] = {"password": "  a  b  ", "string": "5", "number": 5}
        self.source.write_text(json.dumps(data))
        self.assertEqual(self.export().returncode, 0)
        with zipfile.ZipFile(self.xmind) as archive:
            content = json.loads(archive.read("content.json"))
        def titles(topic):
            return [topic["title"]] + [title for child in topic.get("children", {}).get("attached", []) for title in titles(child)]
        nodes = titles(content[0]["rootTopic"])
        self.assertIn('password："  a  b  "', nodes)
        self.assertIn('string："5"', nodes)
        self.assertIn('number：5', nodes)

    def export_args(self, *extra):
        return [sys.executable, str(SKILL / "scripts/export_to_xmind.py"), *extra]

    def write_cases(self, cases):
        data = json.loads(self.content)
        data["testCases"] = cases
        self.source.write_text(json.dumps(data, ensure_ascii=False))

    def write_design(self, modules):
        text = ("# Test design\n\n- runId: `run-xmind-test`\n- requirementId: `REQ-X`\n"
                "- status: `ready_for_approval`\n\n## Test points\n\n")
        for index, module in enumerate(modules, 1):
            text += (f"### TP-{index:03d} 测试点{index}\n\n- requirementRefs: REQ-001\n"
                     f"- modulePath: {module}\n- testTypes: functional\n- methods: scenario\n"
                     "- layer: e2e\n- risk: medium\n- preconditions: 已登录\n- oracle: 结果可见\n\n")
        path = self.root / "test-design.md"
        path.write_text(text, encoding="utf-8")
        return path

    def export_root(self, mode, *paths):
        output = self.root / f"out-{mode}.xmind"
        tree = self.root / f"out-{mode}.json"
        result = subprocess.run(self.export_args(mode, *paths, "--output-xmind", str(output),
                                                 "--output-tree", str(tree)),
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(tree.read_text())["root"]

    @staticmethod
    def nodes(node, kind=None):
        found = [node] if kind is None or node["kind"] == kind else []
        for child in node["children"]:
            found += XMindTests.nodes(child, kind)
        return found

    def plan_modules(self, modules):
        root = self.export_root("plan", "--design", str(self.write_design(modules)))
        points = next(node for node in root["children"] if node["title"].startswith("测试点"))
        return points["children"]

    def test_single_chain_modules_are_merged_and_forks_are_kept(self):
        [chain] = self.plan_modules(["A / B / C"])
        self.assertEqual((chain["kind"], chain["title"]), ("module", "A / B / C"))
        self.assertEqual([child["kind"] for child in chain["children"]], ["test-point"])
        [fork] = self.plan_modules(["A / B / C1", "A / B / C2"])
        self.assertEqual((fork["kind"], fork["title"]), ("module", "A / B"))
        self.assertEqual([child["title"] for child in fork["children"]], ["C1", "C2"])
        self.assertEqual([len(child["children"]) for child in fork["children"]], [1, 1])

        base = json.loads(self.content)["testCases"][0]
        self.write_cases([dict(base, id=f"TC-{index:03d}", modulePath=module.split(" / "))
                          for index, module in enumerate(["A / B / C1", "A / B / C2"], 1)])
        modules = self.export_root("cases", "--input", str(self.source))["children"]
        self.assertEqual([(node["kind"], node["title"]) for node in modules], [("module", "A / B")])
        self.assertEqual([child["title"] for child in modules[0]["children"]], ["C1", "C2"])

    def test_cases_of_one_test_point_are_grouped_only_when_shared(self):
        base = json.loads(self.content)["testCases"]
        first, second = base[0], base[1]
        design = self.write_design(["账户 / 登录", "账户 / 登录 / 安全控制"])
        self.write_cases([first, second, dict(first, id="TC-003", title="密码错误提示")])
        for extra, title in ((["--design", str(design)], "TP-001 测试点1"), ([], "TP-001")):
            with self.subTest(design=bool(extra)):
                [login] = self.export_root("cases", "--input", str(self.source), *extra)["children"]
                [group, security] = login["children"]
                self.assertEqual((group["kind"], group["title"]), ("test-point", title))
                self.assertEqual([case["title"].split(" ")[0] for case in group["children"]], ["TC-001", "TC-003"])
                self.assertEqual((security["kind"], security["title"]), ("module", "安全控制"))
                self.assertEqual([node["kind"] for node in security["children"]], ["test-case"])

    def test_module_and_group_ids_include_the_full_unambiguous_path(self):
        base = json.loads(self.content)["testCases"][0]
        paths = [["A", "Shared"], ["A", "Other"], ["B", "Shared"], ["B", "Other"],
                 ["A", "Shared"], ["B", "Shared"], ["A / Shared"]]
        self.write_cases([dict(base, id=f"TC-{index:03d}", title=f"验证场景{index}", modulePath=path)
                          for index, path in enumerate(paths, 1)])
        root = self.export_root("cases", "--input", str(self.source))
        nodes = self.nodes(root)
        self.assertEqual(len({node["id"] for node in nodes}), len(nodes))
        self.assertEqual(len(self.nodes(root, "test-point")), 2)
        self.assertEqual(len(self.nodes(root, "test-case")), len(paths))
        second = self.export_root("cases", "--input", str(self.source))
        self.assertEqual(root, second)
        plan = self.export_root("plan", "--design", str(self.write_design(["A / Shared", "A / Other", "B / Shared", "B / Other"])))
        nodes = self.nodes(plan)
        self.assertEqual(len({node["id"] for node in nodes}), len(nodes))

    def test_xmind_validation_rejects_duplicate_topic_ids(self):
        self.assertEqual(self.export().returncode, 0)
        with zipfile.ZipFile(self.xmind) as archive:
            entries = {name: archive.read(name) for name in archive.namelist()}
        sheets = json.loads(entries["content.json"])
        root = sheets[0]["rootTopic"]
        root["children"]["attached"][0]["id"] = root["id"]
        entries["content.json"] = json.dumps(sheets)
        with zipfile.ZipFile(self.xmind, "w") as archive:
            for name, content in entries.items():
                archive.writestr(name, content)
        result = subprocess.run(self.export_args("validate", "--input", str(self.xmind)), capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("duplicate XMind topic ID", result.stdout)

    def test_trace_is_folded_and_file_paths_stay_out_of_the_map(self):
        design = SKILL / "assets/test-design-v1.example.md"
        root = self.export_root("cases", "--input", str(self.source), "--design", str(design))
        first = root["children"][0]["children"][0]
        self.assertEqual([node["kind"] for node in first["children"]],
                         ["preconditions", "data-group", "step", "trace"])
        self.assertEqual([node["title"] for node in first["children"][1]["children"]][:1],
                         ['account："active_user@example.test"'])
        self.assertEqual([node["title"] for node in first["children"][2]["children"]], ["预期：登录成功并进入账户首页"])
        titles = [node["title"] for node in self.nodes(root)]
        self.assertIn("追溯：TP-001 · REQ-001", titles)
        self.assertIn("风险：high, 主路径", titles)
        self.assertFalse([title for title in titles if "analysis/" in title or "context/" in title])
        self.assertEqual({node["kind"] for node in self.nodes(root) if node.get("folded") is True}, {"trace"})
        with zipfile.ZipFile(self.root / "out-cases.xmind") as archive:
            sheet = json.loads(archive.read("content.json"))[0]

        def topics(topic):
            yield topic
            for child in topic.get("children", {}).get("attached", []):
                yield from topics(child)

        self.assertEqual({topic.get("branch") for topic in topics(sheet["rootTopic"]) if topic["title"] == "追溯与风险"},
                         {"folded"})
        self.assertEqual({topic.get("branch") for topic in topics(sheet["rootTopic"])
                          if topic["title"].startswith("步骤 1") or topic["title"] == "测试数据"}, {None})

    def test_design_argument_is_optional_and_path_checked(self):
        self.assertEqual(self.export().returncode, 0)
        missing = self.export_args("cases", "--input", str(self.source), "--design", str(self.root / "absent.md"),
                                   "--output-xmind", str(self.xmind), "--output-tree", str(self.tree))
        self.assertEqual(subprocess.run(missing, capture_output=True).returncode, 0)
        link = self.root / "design-link.md"
        link.symlink_to(SKILL / "assets/test-design-v1.example.md")
        for design in (self.source, link):
            with self.subTest(design=design.name):
                args = self.export_args("cases", "--input", str(self.source), "--design", str(design),
                                        "--output-xmind", str(self.root / "new.xmind"), "--output-tree", str(self.tree))
                self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
        self.assertFalse((self.root / "new.xmind").exists())


if __name__ == "__main__":
    unittest.main()
