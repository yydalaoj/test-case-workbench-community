"""Non-interactive Qoder account adapter. No credentials or project tools."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Optional

from .model_api import ModelAPIError


def executable() -> Optional[str]:
    override = os.environ.get("QODER_BIN", "").strip()
    home = Path.home()
    candidates = [
        home / ".local/share/test-case-workbench/qoder/node_modules/.bin/qodercli",
        shutil.which("qodercli"),
        home / ".local/bin/qodercli",
        home / ".npm-global/bin/qodercli",
        Path("/opt/homebrew/bin/qodercli"),
        Path("/usr/local/bin/qodercli"),
    ]
    if override:
        candidates = [shutil.which(override)]
    return next((str(p) for p in candidates if p and Path(p).is_file() and os.access(p, os.X_OK)), None)


def _call(args, prompt="", timeout=30):
    binary = executable()
    if not binary:
        raise ModelAPIError("未找到 Qoder CLI，请安装 @qoder-ai/qodercli 或设置 QODER_BIN")
    env = os.environ.copy()
    env.pop("WORKBENCH_MODEL_API_KEY", None)
    env.pop("QODER_PERSONAL_ACCESS_TOKEN", None)
    env["PATH"] = os.pathsep.join([str(Path(binary).parent), env.get("PATH", ""),
                                  "/opt/homebrew/bin", "/usr/local/bin"])
    try:
        with tempfile.TemporaryDirectory(prefix="workbench-qoder-") as cwd:
            result = subprocess.run([binary, *args], input=prompt, encoding="utf-8", errors="replace",
                                    capture_output=True, timeout=timeout, cwd=cwd, env=env)
    except subprocess.TimeoutExpired as exc:
        raise ModelAPIError("Qoder CLI 请求超时，请检查网络与账号状态") from exc
    except OSError as exc:
        raise ModelAPIError("无法启动 Qoder CLI，请检查安装和 Node.js 环境") from exc
    if result.returncode:
        error = (result.stderr + result.stdout).lower()
        if any(key in error for key in ("login", "not logged in", "unauthorized", "登录")):
            raise ModelAPIError("请先在本机执行 qodercli login 登录 Qoder 账号")
        if any(key in error for key in ("quota", "credit", "rate limit", "额度")):
            raise ModelAPIError("Qoder 额度不足或请求受限，请检查账号用量")
        raise ModelAPIError(f"Qoder CLI 调用失败（退出码 {result.returncode}），请检查安装、网络和账号")
    try:
        response = json.loads(result.stdout)
    except ValueError as exc:
        raise ModelAPIError("Qoder CLI 未返回有效 JSON，请检查 CLI 版本和登录状态") from exc
    if not isinstance(response, dict):
        raise ModelAPIError("Qoder CLI 响应格式异常")
    return response


def check_login():
    if _call(["status", "-o", "json"]).get("logged_in") is not True:
        raise ModelAPIError("Qoder CLI 尚未登录，请在本机执行 qodercli login")


class QoderClient:
    def complete_json(self, system: str, user: str) -> dict:
        system += "\nRespond in the requirement language for prose. Output one JSON object only, with no Markdown fences."
        if "senior test architect" in system:
            system += (" Use REQ-001, REQ-002, ... as atomicRequirements[].id. All requirementRefs, "
                       "including exclusions, must reference these exact atomic IDs, never the document ID. "
                       "Use an empty array for exclusions with no specific reference. Use strings for "
                       "openIssues and include any unresolved clarifications there.")
        envelope = _call([
            "--print", "--model", "auto", "--output-format", "json",
            "--no-session-persistence", "--tools", "", "--strict-mcp-config",
            "--permission-mode", "dont_ask", "--system-prompt", system,
        ], user, timeout=600)
        message = envelope.get("result")
        if envelope.get("is_error") or not isinstance(message, str):
            raise ModelAPIError("Qoder 未完成请求，请检查账号、额度及模型可用性")
        text = message.strip()
        if text.startswith("```") and text.endswith("```"):
            text = text.partition("\n")[2][:-3].strip()
        try:
            result = json.loads(text)
        except ValueError as exc:
            raise ModelAPIError("Qoder 模型输出不是完整的 JSON 对象") from exc
        if not isinstance(result, dict):
            raise ModelAPIError("Qoder 模型输出必须为 JSON 对象")
        return result
