"""CLI exit codes and headless model settings."""
import contextlib
import importlib.util
import io
import os
import unittest
from pathlib import Path
from unittest.mock import call, patch


SCRIPT = Path(__file__).resolve().parents[1] / "test-case-workbench" / "scripts" / "workbench_cli.py"
SPEC = importlib.util.spec_from_file_location("workbench_cli", SCRIPT)
assert SPEC and SPEC.loader
WORKBENCH_CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WORKBENCH_CLI)


class WorkbenchCliTests(unittest.TestCase):
    def test_wait_exit_code_reflects_the_terminal_status(self):
        for status, expected in (("failed", 1), ("completed", 0), ("awaiting_user", 0), ("running", 2)):
            with patch.object(WORKBENCH_CLI, "request", return_value={"status": status}), contextlib.redirect_stdout(io.StringIO()):
                code = WORKBENCH_CLI.main(["run", "wait", "--timeout", "0", "run-1"])
            self.assertEqual(code, expected, status)

    def settings_responder(self, saved):
        def respond(url, method, path, payload=None):
            self.assertEqual(path, "/api/settings/model")
            return dict(saved) if method == "GET" else {**saved, **payload}
        return respond

    def test_settings_set_keeps_fields_that_were_not_given(self):
        saved = {"baseUrl": "https://old.test/v1", "model": "old-model", "requiresApiKey": False, "hasApiKey": True,
                 "temperature": 0.7, "maxTokens": 8000, "timeoutSeconds": 60, "configured": True}
        with patch.object(WORKBENCH_CLI, "request", side_effect=self.settings_responder(saved)) as request, \
                contextlib.redirect_stdout(io.StringIO()):
            code = WORKBENCH_CLI.main(["settings", "set", "--temperature", "0.5"])
        self.assertEqual(code, 0)
        self.assertEqual(request.call_args_list, [
            call("http://127.0.0.1:8765", "GET", "/api/settings/model"),
            call("http://127.0.0.1:8765", "PUT", "/api/settings/model", {
                "baseUrl": "https://old.test/v1", "model": "old-model", "requiresApiKey": False,
                "temperature": 0.5, "maxTokens": 8000, "timeoutSeconds": 60,
            }),
        ])

    def test_settings_set_merges_given_fields_and_sends_the_key_from_the_environment(self):
        saved = {"baseUrl": "https://old.test/v1", "model": "old-model", "requiresApiKey": True,
                 "temperature": 0.7, "maxTokens": 8000, "timeoutSeconds": 60, "configured": True}
        for option, requires_key in ((None, False), ("--api-key-required", True)):
            arguments = ["settings", "set", "--base-url", "https://example.test/v1", "--model", "m1",
                         "--api-key-env", "MODEL_KEY", "--temperature", "0.5"]
            with patch.dict(os.environ, {"MODEL_KEY": "secret-value"}), \
                    patch.object(WORKBENCH_CLI, "request", side_effect=self.settings_responder(saved)) as request, \
                    contextlib.redirect_stdout(io.StringIO()):
                code = WORKBENCH_CLI.main(arguments + (["--no-api-key-required"] if option is None else [option]))
            self.assertEqual(code, 0)
            sent = request.call_args.args[3]
            self.assertEqual(sent, {
                "baseUrl": "https://example.test/v1", "model": "m1", "apiKey": "secret-value", "temperature": 0.5,
                "requiresApiKey": requires_key, "maxTokens": 8000, "timeoutSeconds": 60,
            })
        with patch.dict(os.environ, {"MODEL_KEY": "secret-value"}), \
                patch.object(WORKBENCH_CLI, "request", side_effect=self.settings_responder(saved)) as request, \
                contextlib.redirect_stdout(io.StringIO()):
            code = WORKBENCH_CLI.main(["settings", "set", "--base-url", "https://example.test/v1", "--api-key-env", "MISSING_KEY"])
            self.assertEqual(code, 1)
        self.assertEqual(request.call_count, 0)

    def test_settings_set_without_a_configured_model_requires_base_url_and_model(self):
        saved = {"baseUrl": "", "model": "", "requiresApiKey": True, "temperature": 0.2, "maxTokens": 12000,
                 "timeoutSeconds": 180, "configured": False}
        with patch.object(WORKBENCH_CLI, "request", side_effect=self.settings_responder(saved)) as request, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(WORKBENCH_CLI.main(["settings", "set", "--temperature", "0.5"]), 1)
        self.assertEqual([entry.args[1] for entry in request.call_args_list], ["GET"])

    def test_nothing_to_set_is_an_error(self):
        with patch.object(WORKBENCH_CLI, "request") as request, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(WORKBENCH_CLI.main(["settings", "set"]), 1)
        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
