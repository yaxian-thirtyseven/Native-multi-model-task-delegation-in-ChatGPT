import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install


def models(planner="gpt-6.2-sol"):
    names = (planner, "gpt-6-luna", "gpt-6.2-sol")
    return json.dumps({"models": [{"slug": n, "supported_reasoning_levels": [{"effort": e} for e in ("low", "medium")]} for n in dict.fromkeys(names)]})


class InstallCliContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        (self.home / ".codex").mkdir()
        (self.home / ".agents/plugins").mkdir(parents=True)
        (self.home / ".codex/config.toml").write_text('model = "gpt-6.2-sol"\n')
        (self.home / ".agents/plugins/marketplace.json").write_text('{"name":"target-market"}')

    def cli_mock(self, listed=None, model_json=None):
        calls = []
        def invoke(exe, *args, timeout=12):
            calls.append(args)
            if args == ("--version",): return install.subprocess.CompletedProcess([], 0, "codex 1", "")
            if args == ("login", "status"): return install.subprocess.CompletedProcess([], 0, "", "")
            if args == ("debug", "models"): return install.subprocess.CompletedProcess([], 0, model_json or models(), "")
            if args in (("plugin", "add", "--help"), ("plugin", "list", "--help")):
                return install.subprocess.CompletedProcess([], 0, "", "")
            if args[:2] == ("plugin", "list"):
                return install.subprocess.CompletedProcess([], 0, json.dumps(listed or {"installed": []}), "")
            return install.subprocess.CompletedProcess([], 0, "", "")
        return calls, invoke

    def test_default_planner_is_sol(self):
        calls, invoke = self.cli_mock()
        with patch.object(install, "cli", side_effect=invoke):
            with self.assertRaisesRegex(RuntimeError, "plugin is not confirmed"):
                install.check("codex", self.home, "gpt-6.2-sol", require_installed=True)
        self.assertIn(("debug", "models"), calls)

    def test_custom_planner_not_in_catalog_is_rejected(self):
        calls, invoke = self.cli_mock(model_json=models("gpt-6.2-sol"))
        with patch.object(install, "cli", side_effect=invoke):
            with self.assertRaisesRegex(RuntimeError, "planner gpt-6.3-astra unavailable"):
                install.check("codex", self.home, "gpt-6.3-astra", require_installed=False)
        self.assertNotIn(("plugin", "add", "--help"), calls)

    def test_preflight_does_not_require_installed_plugin(self):
        _, invoke = self.cli_mock()
        with patch.object(install, "cli", side_effect=invoke):
            result = install.check("codex", self.home, "gpt-6.2-sol", require_installed=False)
        self.assertIn("plugin installed/enabled: pending install", result)

    def test_only_queries_named_marketplace_and_enabled_false_fails(self):
        listed = {"installed": [{"pluginId": "multi-model-router@target-market", "installed": True, "enabled": False}]}
        calls, invoke = self.cli_mock(listed=listed)
        with patch.object(install, "cli", side_effect=invoke):
            with self.assertRaisesRegex(RuntimeError, "not confirmed installed"):
                install.check("codex", self.home, "gpt-6.2-sol", require_installed=True)
        self.assertIn(("plugin", "list", "--marketplace", "target-market", "--json"), calls)


if __name__ == "__main__":
    unittest.main()
