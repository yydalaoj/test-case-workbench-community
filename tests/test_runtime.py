"""Regression checks for the source and frozen runtime's shared lifecycle."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "test-case-workbench/backend"))
import runtime_entry as runtime


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"WORKBENCH_DATA_ROOT": self.temp.name,
                                          "TEST_CASE_WORKBENCH_URL": "http://127.0.0.1:19234"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_compatible_service_can_be_reused(self):
        info = {"runtimeVersion": runtime.RUNTIME_VERSION, "dataRoot": str(runtime.data_root())}
        with patch.object(runtime, "service_health", return_value=info):
            self.assertTrue(runtime.service_available())

    def test_wrong_data_root_or_version_is_not_reused(self):
        for info in ({"runtimeVersion": "old", "dataRoot": self.temp.name},
                     {"runtimeVersion": runtime.RUNTIME_VERSION, "dataRoot": self.temp.name + "-other"}):
            with patch.object(runtime, "service_health", return_value=info), self.assertRaises(RuntimeError):
                runtime.service_available()

    def test_clients_never_terminate_shared_backend(self):
        for script in ("workbench_cli.py", "workbench_mcp.py"):
            with patch.object(runtime, "ensure_backend") as start, patch.object(runtime, "stop_backend") as stop, \
                    patch.object(runtime, "run_python_script", return_value=0):
                self.assertEqual(runtime.run_client(script, ["health"]), 0)
                start.assert_called_once()
                stop.assert_not_called()

    def test_cli_url_override_is_used_for_startup(self):
        with patch.object(runtime, "ensure_backend") as start, patch.object(runtime, "run_python_script", return_value=0):
            runtime.run_client("workbench_cli.py", ["--url", "http://localhost:19235", "health"])
            self.assertEqual(runtime.service_address(), ("127.0.0.1", 19235))
            start.assert_called_once()

    def test_cli_help_does_not_start_service(self):
        with patch.object(runtime, "ensure_backend") as start, patch.object(runtime, "run_python_script", return_value=0):
            runtime.run_client("workbench_cli.py", ["--help"])
            start.assert_not_called()

    def test_remote_and_malformed_addresses_rejected(self):
        for value in ("http://example.org:8765", "https://127.0.0.1:8765", "http://127.0.0.1:8765/api", "http://user@localhost:8765"):
            with patch.dict(os.environ, {"TEST_CASE_WORKBENCH_URL": value}), self.assertRaises(RuntimeError):
                runtime.service_address()

    def test_data_directory_lock_is_exclusive(self):
        with runtime.storage_lock():
            with self.assertRaises(RuntimeError), runtime.storage_lock():
                self.fail("second backend acquired the same storage")
        with runtime.storage_lock():
            pass

    def test_failed_start_reaps_only_its_child(self):
        child = MagicMock()
        with patch.object(runtime, "service_available", side_effect=[False, RuntimeError("mismatch")]), \
                patch.object(runtime.subprocess, "Popen", return_value=child), \
                patch.object(runtime, "stop_backend") as stop, self.assertRaises(RuntimeError):
            runtime.ensure_backend()
        stop.assert_called_once_with(child)

    def test_stop_reaches_an_older_runtime_in_the_same_data_directory(self):
        (Path(self.temp.name) / ".runtime.json").write_text(json.dumps(
            {"instanceId": "older-instance", "port": 19234, "token": "older-token"}))
        info = {"runtimeVersion": "0.0.1-older", "dataRoot": str(runtime.data_root()), "instanceId": "older-instance"}
        response = MagicMock()
        response.__enter__.return_value = response
        with patch.dict(os.environ), patch.object(runtime, "service_health", side_effect=[info, info, None]), \
                patch.object(runtime.urllib.request, "urlopen", return_value=response) as opened:
            os.environ.pop("TEST_CASE_WORKBENCH_URL", None)
            self.assertEqual(runtime.request_stop(), 0)
        stop_request = opened.call_args.args[0]
        self.assertEqual(stop_request.full_url, "http://127.0.0.1:19234/api/runtime/stop")
        self.assertEqual(stop_request.get_header("X-workbench-token"), "older-token")

    def test_clients_still_refuse_to_reuse_an_older_runtime(self):
        (Path(self.temp.name) / ".runtime.json").write_text(json.dumps({"instanceId": "older-instance", "port": 19234}))
        info = {"runtimeVersion": "0.0.1-older", "dataRoot": str(runtime.data_root()), "instanceId": "older-instance"}
        with patch.dict(os.environ), patch.object(runtime, "service_health", return_value=info):
            with self.assertRaisesRegex(RuntimeError, "旧版工作台"):
                runtime.discover_backend()
            self.assertTrue(runtime.discover_backend(allow_version_mismatch=True))


if __name__ == "__main__":
    unittest.main()
