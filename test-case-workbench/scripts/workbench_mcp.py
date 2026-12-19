#!/usr/bin/env python3
"""Dependency-free MCP stdio bridge for packaged workbench releases."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional


BASE_URL = os.environ.get("TEST_CASE_WORKBENCH_URL", "http://127.0.0.1:8765").rstrip("/")


def configure_utf8_stdio() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def schema(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    value: dict[str, Any] = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        value["required"] = list(required)
    return value


TOOLS = [
    {"name": "workbench_health", "description": "Check platform and generation-engine availability", "inputSchema": schema({})},
    {"name": "list_projects", "description": "List workbench projects", "inputSchema": schema({})},
    {"name": "create_project", "description": "Create a workbench project", "inputSchema": schema({"name": {"type": "string", "minLength": 1, "maxLength": 80}}, ("name",))},
    {"name": "list_runs", "description": "List runs, optionally filtered by project", "inputSchema": schema({"projectId": {"type": "string"}})},
    {"name": "create_run", "description": "Create a test-case generation run. Call start_analysis separately after creation.", "inputSchema": schema({
        "projectId": {"type": "string"}, "title": {"type": "string", "minLength": 1, "maxLength": 120},
        "requirement": {"type": "string", "minLength": 10, "maxLength": 200000},
        "engine": {"type": "string", "enum": ["qoder", "codex", "model-api"]},
    }, ("projectId", "title", "requirement"))},
    {"name": "start_analysis", "description": "Start requirement analysis and test-plan generation for a draft run", "inputSchema": schema({"runId": {"type": "string"}}, ("runId",))},
    {"name": "get_run", "description": "Get run status, verified artifacts, approval hash, and recent events", "inputSchema": schema({"runId": {"type": "string"}}, ("runId",))},
    {"name": "get_artifact", "description": "Read a verified run artifact", "inputSchema": schema({
        "runId": {"type": "string"},
        "name": {"type": "string", "enum": ["requirement", "technical", "design", "json", "xml", "plan-map", "cases-map"]},
    }, ("runId", "name"))},
    {"name": "approve_design_and_generate", "description": "Approve an exact reviewed design version and start final generation. Only call after explicit user approval.", "inputSchema": schema({
        "runId": {"type": "string"}, "designSha256": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
        "explicitUserApproval": {"type": "boolean", "const": True},
        "decision": {"type": "string", "minLength": 1, "maxLength": 1000},
    }, ("runId", "designSha256", "explicitUserApproval", "decision"))},
]


def api(method: str, path: str, payload: Optional[dict[str, Any]] = None) -> Any:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body).get("detail", body)
        except json.JSONDecodeError:
            detail = body
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接工作台 {BASE_URL}: {exc}") from exc
    return json.loads(body.decode("utf-8")) if body else None


def required(arguments: dict[str, Any], name: str) -> Any:
    value = arguments.get(name)
    if value is None or value == "":
        raise ValueError(f"Missing required argument: {name}")
    return value


def call_tool(name: str, arguments: dict[str, Any]) -> Any:
    if name == "workbench_health":
        return api("GET", "/api/health")
    if name == "list_projects":
        return api("GET", "/api/projects")
    if name == "create_project":
        return api("POST", "/api/projects", {"name": required(arguments, "name")})
    if name == "list_runs":
        project_id = arguments.get("projectId")
        suffix = f"?projectId={urllib.parse.quote(str(project_id))}" if project_id else ""
        return api("GET", f"/api/runs{suffix}")
    if name == "create_run":
        return api("POST", "/api/runs", {
            "projectId": required(arguments, "projectId"),
            "title": required(arguments, "title"), "requirement": required(arguments, "requirement"),
            **({"engine": arguments["engine"]} if "engine" in arguments else {}),
        })
    run_id = urllib.parse.quote(str(required(arguments, "runId")))
    if name == "start_analysis":
        return api("POST", f"/api/runs/{run_id}/execute")
    if name == "get_run":
        return api("GET", f"/api/runs/{run_id}")
    if name == "get_artifact":
        artifact = urllib.parse.quote(str(required(arguments, "name")))
        return api("GET", f"/api/runs/{run_id}/artifacts/{artifact}")
    if name == "approve_design_and_generate":
        digest = str(required(arguments, "designSha256"))
        if arguments.get("explicitUserApproval") is not True:
            raise ValueError("explicitUserApproval must be true")
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("designSha256 must be a lowercase SHA-256")
        return api("POST", f"/api/runs/{run_id}/approve", {
            "designSha256": digest, "decision": required(arguments, "decision"),
        })
    raise ValueError(f"Unknown tool: {name}")


def send(identifier: Any, result: Any = None, error: Optional[dict[str, Any]] = None) -> None:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": identifier}
    if error is not None:
        message["error"] = error
    else:
        message["result"] = result
    sys.stdout.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def handle(message: dict[str, Any]) -> None:
    identifier = message.get("id")
    method = message.get("method")
    if identifier is None:
        return
    if method == "initialize":
        params = message.get("params")
        requested = params.get("protocolVersion", "2025-06-18") if isinstance(params, dict) else "2025-06-18"
        send(identifier, {
            "protocolVersion": requested,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "test-case-workbench", "version": "0.2.0"},
            "instructions": "Never approve a test design unless the user explicitly reviewed and approved that exact design SHA-256.",
        })
    elif method == "ping":
        send(identifier, {})
    elif method == "tools/list":
        send(identifier, {"tools": TOOLS})
    elif method == "tools/call":
        params = message.get("params")
        params = params if isinstance(params, dict) else {}
        try:
            arguments = params.get("arguments")
            if arguments is not None and not isinstance(arguments, dict):
                raise TypeError("arguments must be a JSON object")
            value = call_tool(str(params.get("name", "")), arguments or {})
            send(identifier, {
                "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False, indent=2)}],
                "structuredContent": {"items": value} if isinstance(value, list) else value,
                "isError": False,
            })
        except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
            send(identifier, {
                "content": [{"type": "text", "text": str(exc)}], "isError": True,
            })
    else:
        send(identifier, error={"code": -32601, "message": f"Method not found: {method}"})


def main() -> int:
    configure_utf8_stdio()
    for line in sys.stdin:
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            print(f"Invalid MCP message: {exc}", file=sys.stderr)
            send(None, error={"code": -32700, "message": "Parse error"})
            continue
        try:
            if isinstance(value, dict):
                handle(value)
        except Exception as exc:  # One malformed request must not end the stdio loop.
            print(f"Unhandled MCP message error: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
