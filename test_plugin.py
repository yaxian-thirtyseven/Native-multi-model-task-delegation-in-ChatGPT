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


class RoutingPolicyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = (Path(__file__).parent / "plugins/multi-model-router/skills/cost-router/SKILL.md").read_text(encoding="utf-8")

    def test_dispatch_budget_and_permissions(self):
        self.assertLess(len(self.rules.encode()), 4000)
        for rule in ("纯对话", "不逐级试跑", "单一任务最多一次额外调用",
                     "混合任务默认最多两次", "均合计原生派单和外部调用",
                     'fork_turns="none"', "当前已是目标模型则直接做对应部分",
                     "分别核实当前模型和可派生能力", "用通用 worker 指定目标模型",
                     "仅回退受影响部分，其他部分照计划执行", "实际执行者及是否回退",
                     "禁止 followup_task 循环、自动二审和重复验证", "不扩大权限"):
            with self.subTest(rule=rule):
                self.assertIn(rule, self.rules)

    def test_tier_boundaries(self):
        tiers = self.rules.splitlines()
        luna = next(line for line in tiers if line.startswith("1. "))
        flash = next(line for line in tiers if line.startswith("2. "))
        sol = next(line for line in tiers if line.startswith("3. "))
        astra = next(line for line in tiers if line.startswith("4. "))
        for rule in ("gpt-6-luna", "批处理优先于短任务例外", "操作文件前整批只派一次 worker_luna",
                     "不按文件或步骤拆单", "不复制名单", "不发往外部 API"):
            self.assertIn(rule, luna)
        for rule in ("deepseek-flash 仅用于中等、独立", "公开脱敏摘要", "已获用户授权且 WSL 本机存在",
                     "优先调用一次 --sanitized-code", "禁止外发",
                     "不重试、不绕过沙盒"):
            self.assertIn(rule, flash)
        self.assertIn("gpt-6.2-sol（worker_sol）处理困难及高风险实现", sol)
        self.assertIn("新旧存档兼容、状态及奖励逻辑、隔离回归测试", sol)
        self.assertIn("gpt-6.3-astra 仅处理极难且无法通过既有机制解决的核心", astra)
        self.assertIn("未查清业务细节、涉及存档或高风险本身不升档", astra)

    def test_mixed_assignment_and_handoff(self):
        for rule in ("先找可独立验收的边界，仅在拆分有净收益时按档合并",
                     "依赖通过简短接口交接，明确文件归属，不并行修改同一文件",
                     "图标和资源校验及分页实现合并交 Luna",
                     "20 人存档迁移、奖励状态、新旧兼容和隔离回归交 Sol",
                     "仅格式推导交 Astra，输出格式约定供 Sol 迁移"):
            with self.subTest(rule=rule):
                self.assertIn(rule, self.rules)


if __name__ == "__main__":
    unittest.main()
