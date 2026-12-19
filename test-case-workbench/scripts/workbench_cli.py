#!/usr/bin/env python3
"""Command-line client for the local AI test case workbench API."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional


def configure_utf8_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def request(base_url: str, method: str, path: str, payload: Optional[dict] = None) -> Any:
    url = f"{base_url.rstrip('/')}{path}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body).get("detail", body)
        except json.JSONDecodeError:
            detail = body
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接工作台 {base_url}: {exc}") from exc
    if not body:
        return None
    return json.loads(body.decode("utf-8"))


def emit(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def requirement_text(args: argparse.Namespace) -> str:
    if args.requirement_file:
        return Path(args.requirement_file).read_text(encoding="utf-8")
    if args.requirement == "-":
        return sys.stdin.read()
    return args.requirement


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AI test case workbench CLI")
    parser.add_argument("--url", default=os.environ.get("TEST_CASE_WORKBENCH_URL", "http://127.0.0.1:8765"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("health")

    project = commands.add_parser("project")
    project_commands = project.add_subparsers(dest="project_command", required=True)
    project_commands.add_parser("list")
    project_create = project_commands.add_parser("create")
    project_create.add_argument("name")

    run = commands.add_parser("run")
    run_commands = run.add_subparsers(dest="run_command", required=True)
    run_list = run_commands.add_parser("list")
    run_list.add_argument("--project")
    run_create = run_commands.add_parser("create")
    run_create.add_argument("--project", required=True)
    run_create.add_argument("--title", required=True)
    requirement_group = run_create.add_mutually_exclusive_group(required=True)
    requirement_group.add_argument("--requirement", help="Requirement text; use - to read stdin")
    requirement_group.add_argument("--requirement-file")
    run_create.add_argument("--engine", choices=("qoder", "codex", "model-api"), help="Use a specific engine instead of the workbench default")
    run_create.add_argument("--start", action="store_true")
    for name in ("start", "status"):
        sub = run_commands.add_parser(name)
        sub.add_argument("run_id")
    approve = run_commands.add_parser("approve")
    approve.add_argument("run_id")
    approve.add_argument("--design-sha", required=True)
    approve.add_argument("--decision", default="用户通过 CLI 明确批准测试设计")
    wait = run_commands.add_parser("wait")
    wait.add_argument("run_id")
    wait.add_argument("--interval", type=float, default=2.5)
    wait.add_argument("--timeout", type=float, default=3600)
    artifact = run_commands.add_parser("artifact")
    artifact.add_argument("run_id")
    artifact.add_argument("name", choices=("requirement", "technical", "design", "json", "xml", "plan-map", "cases-map"))
    download = run_commands.add_parser("download")
    download.add_argument("run_id")
    download.add_argument("format", choices=("xml", "plan-xmind", "cases-xmind"))
    download.add_argument("output")

    settings = commands.add_parser("settings")
    settings_commands = settings.add_subparsers(dest="settings_command", required=True)
    settings_commands.add_parser("show")
    settings_test = settings_commands.add_parser("test")
    settings_test.add_argument("--api-key-env", default="WORKBENCH_MODEL_API_KEY")
    settings_set = settings_commands.add_parser("set")
    settings_set.add_argument("--base-url")
    settings_set.add_argument("--model")
    settings_set.add_argument("--api-key-env", help="Save the API Key read from this environment variable")
    key_required = settings_set.add_mutually_exclusive_group()
    key_required.add_argument("--no-api-key-required", action="store_true")
    key_required.add_argument("--api-key-required", action="store_true")
    settings_set.add_argument("--clear-api-key", action="store_true")
    settings_set.add_argument("--temperature", type=float)
    settings_set.add_argument("--max-tokens", type=int)
    settings_set.add_argument("--timeout-seconds", type=int)
    return parser


def download(base_url: str, run_id: str, format_name: str, output: str) -> dict:
    url = f"{base_url.rstrip('/')}/api/runs/{urllib.parse.quote(run_id)}/download/{format_name}"
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"下载失败，HTTP {exc.code}") from exc
    path = Path(output).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return {"ok": True, "output": str(path), "bytes": len(body)}


def main(argv: Optional[list[str]] = None) -> int:
    configure_utf8_stdio()
    args = build_parser().parse_args(argv)
    try:
        if args.command == "health":
            result = request(args.url, "GET", "/api/health")
        elif args.command == "project" and args.project_command == "list":
            result = request(args.url, "GET", "/api/projects")
        elif args.command == "project":
            result = request(args.url, "POST", "/api/projects", {"name": args.name})
        elif args.command == "settings" and args.settings_command == "show":
            result = request(args.url, "GET", "/api/settings/model")
        elif args.command == "settings" and args.settings_command == "set":
            payload = {name: value for name, value in {
                "baseUrl": args.base_url, "model": args.model, "temperature": args.temperature,
                "maxTokens": args.max_tokens, "timeoutSeconds": args.timeout_seconds,
                "requiresApiKey": False if args.no_api_key_required else True if args.api_key_required else None,
                "clearApiKey": True if args.clear_api_key else None,
            }.items() if value is not None}
            if args.api_key_env:
                key = os.environ.get(args.api_key_env, "").strip()
                if not key:
                    raise RuntimeError(f"环境变量 {args.api_key_env} 未设置或为空")
                payload["apiKey"] = key
            if not payload:
                raise RuntimeError("settings set 至少需要一个要修改的选项")
            # The update endpoint replaces the whole record, so unsent fields keep their saved values.
            current = request(args.url, "GET", "/api/settings/model")
            merged = {name: payload.get(name, current.get(name)) for name in (
                "baseUrl", "model", "requiresApiKey", "temperature", "maxTokens", "timeoutSeconds",
            )}
            if not merged["baseUrl"] or not merged["model"]:
                raise RuntimeError("模型 API 尚未配置，请同时提供 --base-url 和 --model")
            merged.update({name: value for name, value in payload.items() if name not in merged})
            result = request(args.url, "PUT", "/api/settings/model", merged)
        elif args.command == "settings":
            key = os.environ.get(args.api_key_env)
            result = request(args.url, "POST", "/api/settings/model/test", {"apiKey": key} if key else {})
        elif args.run_command == "list":
            suffix = f"?projectId={urllib.parse.quote(args.project)}" if args.project else ""
            result = request(args.url, "GET", f"/api/runs{suffix}")
        elif args.run_command == "create":
            result = request(args.url, "POST", "/api/runs", {
                "projectId": args.project, "title": args.title,
                "requirement": requirement_text(args), **({"engine": args.engine} if args.engine else {}),
            })
            if args.start:
                request(args.url, "POST", f"/api/runs/{result['id']}/execute")
                result = request(args.url, "GET", f"/api/runs/{result['id']}")
        elif args.run_command == "start":
            result = request(args.url, "POST", f"/api/runs/{args.run_id}/execute")
        elif args.run_command == "status":
            result = request(args.url, "GET", f"/api/runs/{args.run_id}")
        elif args.run_command == "approve":
            result = request(args.url, "POST", f"/api/runs/{args.run_id}/approve", {
                "designSha256": args.design_sha, "decision": args.decision,
            })
        elif args.run_command == "artifact":
            result = request(args.url, "GET", f"/api/runs/{args.run_id}/artifacts/{args.name}")
        elif args.run_command == "download":
            result = download(args.url, args.run_id, args.format, args.output)
        elif args.run_command == "wait":
            deadline = time.monotonic() + args.timeout
            while True:
                result = request(args.url, "GET", f"/api/runs/{args.run_id}")
                if result.get("status") not in {"running", "draft"} or time.monotonic() >= deadline:
                    break
                time.sleep(max(args.interval, 0.25))
        else:
            raise RuntimeError("不支持的命令")
        emit(result)
        if args.command == "run" and args.run_command == "wait":
            # Exit 1 for a failed run and 2 for a wait that timed out, so scripts can branch on it.
            if result.get("status") == "failed":
                return 1
            if result.get("status") in {"running", "draft"}:
                print(f"等待超时，运行仍为 {result['status']}", file=sys.stderr)
                return 2
        return 0
    except (OSError, RuntimeError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
