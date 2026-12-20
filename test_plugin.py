"""Isolated end-to-end smoke test for the local Codex plugin."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLUGIN_NAME = "multi-model-router"
SKILL_NAME = "cost-router"


def run_cli(args: list[str], *, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["codex", *args], cwd=cwd, env=env, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)


class PluginInstallTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("codex"), "Codex CLI is not installed")
    def test_local_plugin_install_and_skill_discovery(self) -> None:
        with tempfile.TemporaryDirectory(dir=Path.home(), prefix="codex-plugin-test-") as temp:
            home = Path(temp)
            shutil.copytree(ROOT / ".agents", home / ".agents")
            shutil.copytree(ROOT / "plugins", home / "plugins")
            codex_home = home / ".codex"
            codex_home.mkdir()
            env = os.environ.copy()
            env.update({"HOME": str(home), "CODEX_HOME": str(codex_home)})

            added = run_cli(["plugin", "add", f"{PLUGIN_NAME}@personal-local", "--json"], cwd=home, env=env)
            self.assertEqual(added.returncode, 0, added.stderr)
            listing = run_cli(["plugin", "list", "--json"], cwd=home, env=env)
            self.assertEqual(listing.returncode, 0, listing.stderr)
            payload = json.loads(listing.stdout)
            installed = payload.get("installed", [])
            match = next((p for p in installed if p.get("name") == PLUGIN_NAME), None)
            self.assertIsNotNone(match, payload)
            self.assertTrue(match.get("enabled"), match)

            prompt = run_cli(["debug", "prompt-input"], cwd=home, env=env)
            self.assertEqual(prompt.returncode, 0, prompt.stderr)
            self.assertIn(SKILL_NAME, prompt.stdout)

    def test_skill_rules_and_plugin_metadata(self) -> None:
        meta = json.loads((ROOT / "plugins/multi-model-router/.codex-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["name"], PLUGIN_NAME)
        self.assertTrue(meta["version"])
        self.assertTrue(meta["skills"])
        skill = (ROOT / "plugins/multi-model-router/skills/cost-router/SKILL.md").read_text(encoding="utf-8")
        for rule in ("worker_luna", "gpt-6-luna", "工具优先", "未经明确要求不使用 Persistent"):
            with self.subTest(rule=rule):
                self.assertIn(rule, skill)


class RoutingBudgetTest(unittest.TestCase):
    def test_dispatch_budget(self):
        from pathlib import Path
        rules = (Path(__file__).parent / "plugins/multi-model-router/skills/cost-router/SKILL.md").read_text(encoding="utf-8")
        self.assertLess(len(rules.encode()), 2500)
        for term in ("纯对话", "主线程须将全部执行派单", "一次交一个 worker_luna", 'fork_turns="none"',
                     "不轮询", "followup_task", "reviewer_sol", "连续两次失败后", "随即优先 followup_task 交还原 worker_luna"):
            self.assertIn(term, rules)
        self.assertEqual(rules.count("目标、范围、约束"), 2)
        self.assertIn("所有独立 exec 含返工须授权", rules)


if __name__ == "__main__":
    unittest.main()
