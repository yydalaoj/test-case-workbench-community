"""P1-06 isolated, sequential, resumable experiment. No model calls without --limit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SAMPLES = {k: HERE / "samples" / (k + ".md") for k in ("upload", "login", "discount", "order", "roles")}
MODEL = "gpt-6.3-astra"
FLAGS = ["--ephemeral", "--ignore-user-config", "-m", MODEL, "-c", 'model_reasoning_effort="high"',
         "--disable", "multi_agent"]
PROMPT = """只根据以下需求直接设计可独立执行、可交付的测试用例。不要使用工具、Skill、外部材料或历史记录。
仅返回一个 JSON 对象：{"questions":[],"requirements":["需求编号"],"testCases":[{"title":"标题","priority":"P1","modulePath":["模块"],"risk":["风险"],"requirementRefs":["需求编号"],"preconditions":[],"testData":{},"steps":[{"action":"操作","expected":"预期"}]}]}。questions 为需澄清的问题字符串数组，若有关键歧义无法交付，可只返回问题和空用例列表。需求正文如下：
"""
STOP = re.compile(r"quota|usage limit|rate.limit|exceeded.*limit|insufficient|额度|认证失败|未登录|unauthori[sz]ed|authentication|not logged|sign in|log in to codex|login required|invalid.api.key|\b(?:401|429)\b", re.I)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def body(key):
    return "# " + key + "\n\n" + SAMPLES[key].read_text(encoding="utf-8").strip() + "\n"


def schedule():
    return [(key, arm, n) for n in range(1, 4) for i, key in enumerate(SAMPLES)
            for arm in ("AB" if (i + n) % 2 else "BA")]


def freeze(digest):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    if git("status", "--porcelain", "--", "outputs/generate-test-cases", "test-case-workbench/backend"):
        raise ValueError("未冻结的引擎或 Skill 变更")
    return dict(commit=git("rev-parse", "HEAD"), skill=git("rev-parse", "HEAD:outputs/generate-test-cases"),
                runner=sha(Path(__file__).read_bytes()), judge=digest, model=MODEL, effort="high",
                cli=subprocess.check_output(["codex", "--version"], text=True).strip(), flags=FLAGS,
                cache="unknown", clarification="none", maxSeconds=1800,
                samples={k: dict(source=str(v.relative_to(ROOT)), raw=sha(v.read_bytes()),
                                 input=sha(body(k).encode())) for k, v in SAMPLES.items()})


def events(path):
    errors, usage = [], []
    with path.open(errors="replace") as stream:
        for line in stream:
            try:
                e = json.loads(line)
            except ValueError:
                if STOP.search(line):
                    errors.append(line[:300])
                continue
            if not isinstance(e, dict):
                continue
            if e.get("type") in ("turn.failed", "error"):
                errors.append(str(e.get("error") or e.get("message"))[:500])
            if e.get("type") == "turn.completed" and isinstance(e.get("usage"), dict):
                usage.append(e["usage"])
    return errors, usage or None


def call(cmd, path, cwd, deadline, row):
    start = time.monotonic()
    if start >= deadline:
        raise TimeoutError("工作流超时")
    with path.open("x") as log:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            code = p.wait(timeout=deadline - start)
        except BaseException:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            raise
        finally:
            errors, usage = events(path)
            row["calls"].append(dict(stage=path.stem, seconds=round(time.monotonic()-start, 2),
                                     exit=p.returncode, usage=usage, errors=errors[-2:]))
            if any(STOP.search(e) for e in errors):
                row["halt"] = True
    if row.get("halt") or code:
        raise RuntimeError(errors[-1] if errors else "Codex exit " + str(code))
    return subprocess.CompletedProcess(cmd, code)


def direct(folder, row, deadline):
    out = folder / "answer.json"
    cmd = ["codex", "exec", "--skip-git-repo-check", "--json", "--sandbox", "read-only",
           *FLAGS, "--disable", "shell_tool", "-o", str(out), PROMPT + body(row["sample"])]
    call(cmd, folder / "direct.jsonl", folder, deadline, row)
    result = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", out.read_text().strip()))
    cases = result["testCases"]
    if not isinstance(cases, list) or not (cases or result.get("questions")):
        raise ValueError("无用例且无澄清")
    for c in cases:
        if not c.get("title") or not c.get("steps") or not all(
                s.get("action") and s.get("expected") for s in c["steps"]):
            raise ValueError("用例标题、步骤或预期缺失")
    refs = set(result.get("requirements", []))
    used = {r for c in cases for r in c.get("requirementRefs", [])}
    if refs and cases:
        row["trace"] = [len(used & refs), len(refs)]
    return result

def platform_run(folder, row, deadline):
    from fastapi.testclient import TestClient
    from app import main

    original = main.run_command

    def measured(cmd, log):
        if cmd[1] == "exec":
            return call(cmd[:2] + FLAGS + cmd[2:], log, Path(cmd[cmd.index("-C")+1]), deadline, row)
        return original(cmd, log)

    main.run_command = measured
    try:
        with TestClient(main.app, base_url="http://127.0.0.1") as client:
            key = row["sample"]
            r = client.post("/api/runs", json=dict(projectId="project-demo", title=key,
                            requirement=SAMPLES[key].read_text(), engine="codex"))
            r.raise_for_status()
            rid = row["runId"] = r.json()["id"]
            base = "/api/runs/" + rid
            run = main.RUNS_ROOT / rid
            if (run / "context/requirement.md").read_bytes() != body(key).encode():
                raise ValueError("两组输入不一致")
            client.post(base + "/execute").raise_for_status()
            state = client.get(base).json()
            if state["stage"] == "awaiting-input" and state["status"] == "awaiting_user":
                return {"testCases": [], "questions": [(run/"analysis/T1-requirement-analysis.md").read_text()]}
            if state["canApprove"] and not row.get("halt"):
                row["approved"] = state["designSha256"]
                client.post(base + "/approve", json=dict(designSha256=row["approved"],
                            decision="离线基线自动确认原计划，未进行人工修订")).raise_for_status()
                state = client.get(base).json()
            row["stage"] = state["stage"]
            if state["status"] != "completed" or not state["artifacts"]["has"]["json"]:
                raise ValueError(state.get("error") or state["stage"])
            metrics = state["artifacts"]["coverage"]["metrics"]
            for name, field in [("trace","requirementTraceability"),("points","testPointFulfillment")]:
                row[name] = [metrics[field]["covered"], metrics[field]["total"]]
            return read(main.verified_file(main.get_run_row(rid), "output/test-cases.json"))
    finally:
        main.run_command = original

def blocked(rows):
    return (any(r.get("halt") or r["status"] == "running" for r in rows) or
            len(rows) >= 2 and all(r["status"] == "failed" for r in rows[-2:]))


def run(root, limit, judge):
    import fcntl
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root/"lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        frozen = freeze(judge)
        if (root/"manifest.json").exists():
            if frozen != read(root/"manifest.json"):
                raise ValueError("冻结信息已变化")
        else:
            write(root/"manifest.json", frozen)
        os.environ["WORKBENCH_DATA_ROOT"] = str(root/"data")
        os.environ["WORKBENCH_SKILL_ROOT"] = str(ROOT/"outputs/generate-test-cases")
        os.environ["CODEX_BIN"] = shutil.which("codex")
        sys.path.insert(0, str(ROOT/"test-case-workbench/backend"))
        rows = [read(f) for f in sorted(root.glob("[0-9][0-9]/record.json"))]
        for i, (key, arm, repeat) in enumerate(schedule()[:limit], 1):
            if i <= len(rows):
                if rows[i-1]["index"] != i:
                    raise ValueError("账本不连续")
                continue
            if blocked(rows) or (root/"STOP").exists():
                print("STOP", flush=True)
                break
            if freeze(judge) != frozen:
                raise ValueError("实验期间发生变更")
            folder = root / f"{i:02}"
            folder.mkdir()
            start = time.monotonic()
            row = dict(index=i, sample=key, arm=arm, repeat=repeat, status="running", calls=[],
                       started=datetime.now(timezone.utc).isoformat(), input=frozen["samples"][key]["input"],
                       actualModel=None, actualEffort=None, editMinutes=None)
            write(folder/"record.json", row)
            print(i, key, arm, row["started"], flush=True)
            try:
                result = (direct if arm == "A" else platform_run)(folder, row, start+1800)
                write(folder/"result.json", result)
                row.update(count=len(result["testCases"]), resultHash=sha((folder/"result.json").read_bytes()),
                           status="generated" if result["testCases"] else "clarification")
            except Exception as exc:
                row.update(status="failed", error=str(exc)[:500])
                if STOP.search(str(exc)):
                    row["halt"] = True
            row["seconds"] = round(time.monotonic()-start, 2)
            write(folder/"record.json", row)
            rows.append(row)
            print(i, row["status"], row["seconds"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--judge-sha256", required=True)
    parser.add_argument("--limit", type=int, default=0, choices=range(31))
    opts = parser.parse_args()
    if not re.fullmatch("[a-f0-9]{64}", opts.judge_sha256):
        parser.error("需预先冻结裁判 SHA-256")
    run(opts.root.resolve(), opts.limit, opts.judge_sha256)
