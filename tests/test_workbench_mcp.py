from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "test-case-workbench" / "scripts" / "workbench_mcp.py"
SPEC = importlib.util.spec_from_file_location("workbench_mcp", SCRIPT)
assert SPEC and SPEC.loader
WORKBENCH_MCP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WORKBENCH_MCP)


class WorkbenchMcpTests(unittest.TestCase):
    def test_exposes_nine_tools(self) -> None:
        self.assertEqual(9, len(WORKBENCH_MCP.TOOLS))

    def test_create_run_routes_expected_payload(self) -> None:
        with patch.object(WORKBENCH_MCP, "api", return_value={"status": "draft"}) as api:
            result = WORKBENCH_MCP.call_tool("create_run", {
                "projectId": "project-1", "title": "Draft", "requirement": "A valid requirement",
                "engine": "model-api",
            })
        self.assertEqual({"status": "draft"}, result)
        api.assert_called_once_with("POST", "/api/runs", {
            "projectId": "project-1", "title": "Draft", "requirement": "A valid requirement",
            "engine": "model-api",
        })

    def test_approval_requires_explicit_user_confirmation(self) -> None:
        with self.assertRaisesRegex(ValueError, "explicitUserApproval"):
            WORKBENCH_MCP.call_tool("approve_design_and_generate", {
                "runId": "run-1", "designSha256": "a" * 64,
                "explicitUserApproval": False, "decision": "approved",
            })

    def test_malformed_requests_return_errors_without_stopping_the_loop(self) -> None:
        import io
        from unittest.mock import patch

        def call(message: object) -> str:
            output = io.StringIO()
            with patch("sys.stdin", io.StringIO(json.dumps(message) + "\n")), patch("sys.stdout", output), \
                    patch.object(WORKBENCH_MCP, "api", return_value={"ok": True}) as api:
                WORKBENCH_MCP.main()
            api.assert_not_called()
            return output.getvalue()

        for arguments in ("project-1", ["project-1"], 7, True):
            reply = json.loads(call({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": {"name": "list_runs", "arguments": arguments}}))
            self.assertEqual(reply["id"], 1)
            self.assertTrue(reply["result"]["isError"])
            self.assertIn("arguments must be a JSON object", reply["result"]["content"][0]["text"])

        with patch("sys.stdin", io.StringIO("{not json}\n" + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}) + "\n")), \
                patch("sys.stdout", output := io.StringIO()):
            WORKBENCH_MCP.main()
        replies = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(replies[1], {"jsonrpc": "2.0", "id": 2, "result": {}})

        with patch("sys.stdin", io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 3, "method": "initialize", "params": []}) + "\n")), \
                patch("sys.stdout", output := io.StringIO()):
            WORKBENCH_MCP.main()
        self.assertEqual(json.loads(output.getvalue())["id"], 3)


if __name__ == "__main__":
    unittest.main()
