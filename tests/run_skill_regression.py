#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import sys
import subprocess
import tempfile
from copy import deepcopy
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "outputs/generate-test-cases"
FIXTURES = ROOT / "tests/fixtures"
CHECKS = 0


def run(name: str, arguments: list[str], expected: set[int] = {0}) -> str:
    global CHECKS
    result = subprocess.run(
        [sys.executable, *arguments],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPYCACHEPREFIX": str(Path(tempfile.gettempdir()) / "workbench-test-pycache")},
    )
    if result.returncode not in expected:
        raise AssertionError(
            f"{name}: expected {sorted(expected)}, got {result.returncode}\n"
            f"stdout={result.stdout}\nstderr={result.stderr}"
        )
    CHECKS += 1
    return result.stdout + result.stderr


def script(name: str) -> str:
    return str(SKILL / "scripts" / name)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="skill-regression-") as raw:
        temp = Path(raw).resolve()
        run_dir = temp / "run"
        run("init", [script("init_session.py"), str(run_dir), "--run-id", "regression-001"])
        run(
            "resume",
            [script("init_session.py"), str(run_dir), "--run-id", "regression-001", "--resume"],
        )
        run(
            "duplicate init rejected",
            [script("init_session.py"), str(run_dir), "--run-id", "regression-001"],
            {1},
        )

        manifest = run_dir / "context/manifest.json"
        run(
            "manifest create",
            [
                script("validate_inputs.py"),
                "create",
                str(manifest),
                "--input",
                str(FIXTURES / "requirements.md"),
                "--run-id",
                "regression-001",
            ],
        )
        run(
            "manifest verify",
            [script("validate_inputs.py"), "verify", str(manifest), "--run-id", "regression-001"],
        )

        design_report = temp / "design-report.json"
        run(
            "design valid",
            [
                script("validate_design.py"),
                str(SKILL / "assets/test-design-v1.example.md"),
                "--report",
                str(design_report),
            ],
        )
        report = json.loads(design_report.read_text(encoding="utf-8"))
        digest = hashlib.sha256(
            (SKILL / "assets/test-design-v1.example.md").read_bytes()
        ).hexdigest()
        assert report["ok"] is True and report["designSha256"] == digest
        run(
            "design invalid",
            [script("validate_design.py"), str(FIXTURES / "invalid-design.md")],
            {1},
        )

        cases = SKILL / "assets/test-cases-v1.example.json"
        run(
            "cases valid and design bound",
            [script("validate_cases.py"), str(cases), "--design", str(design_report)],
        )
        run(
            "cases invalid",
            [script("validate_cases.py"), str(FIXTURES / "invalid-cases.json")],
            {1},
        )
        baseline_payload = json.loads(cases.read_text(encoding="utf-8"))
        duplicate_payload = deepcopy(baseline_payload)
        duplicate_case = deepcopy(duplicate_payload["testCases"][0])
        duplicate_case["id"] = "TC-999"
        duplicate_payload["testCases"].append(duplicate_case)
        duplicate_path = temp / "duplicate-content.json"
        duplicate_path.write_text(
            json.dumps(duplicate_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        duplicate_result = run(
            "cross-id duplicate content rejected",
            [script("validate_cases.py"), str(duplicate_path)],
            {1},
        )
        assert "duplicate_case_content" in duplicate_result

        modified_payload = deepcopy(baseline_payload)
        modified_payload["testCases"][0]["priority"] = "P1"
        modified_path = temp / "modified-version.json"
        modified_path.write_text(
            json.dumps(modified_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        version_report = json.loads(
            run(
                "version lineage accepts stable ID content revision",
                [script("compare_case_versions.py"), str(cases), str(modified_path)],
            )
        )
        assert version_report["ok"] is True
        assert version_report["summary"]["modifiedCount"] == 1

        renumbered_payload = deepcopy(baseline_payload)
        renumbered_payload["testCases"][0]["id"] = "TC-999"
        renumbered_path = temp / "renumbered-version.json"
        renumbered_path.write_text(
            json.dumps(renumbered_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        renumbered_result = run(
            "version lineage rejects stable scenario renumbering",
            [script("compare_case_versions.py"), str(cases), str(renumbered_path)],
            {2},
        )
        assert "renumberedScenarios" in renumbered_result
        run(
            "coverage complete",
            [
                script("build_coverage_report.py"),
                str(design_report),
                str(cases),
                "--fail-on-gaps",
            ],
        )
        mismatch = run(
            "coverage rejects old design and gaps",
            [
                script("build_coverage_report.py"),
                str(design_report),
                str(FIXTURES / "special-chars.json"),
                "--fail-on-gaps",
            ],
            {1},
        )
        assert "design_version_mismatch" in mismatch

        merged = temp / "merged.json"
        run(
            "merge valid",
            [
                script("merge_case_batches.py"),
                str(merged),
                str(FIXTURES / "batch-1.json"),
                str(FIXTURES / "batch-2.json"),
            ],
        )
        run(
            "merge conflict",
            [
                script("merge_case_batches.py"),
                str(temp / "conflict.json"),
                str(FIXTURES / "batch-1.json"),
                str(FIXTURES / "batch-conflict.json"),
            ],
            {1},
        )

        xml = temp / "cases.xml"
        run(
            "convert xml",
            [
                script("convert_cases_to_xml.py"),
                "--input",
                str(cases),
                "--output",
                str(xml),
                "--xsd",
                str(SKILL / "assets/test-cases-xml-v1.xsd"),
            ],
        )
        run(
            "validate xml round trip",
            [
                script("validate_cases_xml.py"),
                "--xml",
                str(xml),
                "--json",
                str(cases),
                "--xsd",
                str(SKILL / "assets/test-cases-xml-v1.xsd"),
            ],
        )
        special_xml = temp / "special.xml"
        run(
            "special characters round trip",
            [
                script("convert_cases_to_xml.py"),
                "--input",
                str(FIXTURES / "special-chars.json"),
                "--output",
                str(special_xml),
                "--xsd",
                str(SKILL / "assets/test-cases-xml-v1.xsd"),
            ],
        )
        run(
            "doctype rejected",
            [
                script("validate_cases_xml.py"),
                "--xml",
                str(FIXTURES / "doctype.xml"),
                "--skip-xsd",
            ],
            {1},
        )
        run(
            "same path rejected",
            [
                script("convert_cases_to_xml.py"),
                "--input",
                str(cases),
                "--output",
                str(cases),
                "--force",
            ],
            {1},
        )

    print(f"REGRESSION_OK: {CHECKS} positive/negative gates passed")


if __name__ == "__main__":
    main()
