import json
import tempfile
import unittest
from pathlib import Path

import tomllib

import config_setup


class PrepareTests(unittest.TestCase):
    def test_batch_hint_preserves_existing_instructions(self):
        before = b"local rules\r\n"
        merged = config_setup.batch_hint(before)
        self.assertTrue(merged.startswith(before))
        self.assertIn(b"multi-model-router:cost-router", merged)
        self.assertIn("编写或修改函数、脚本和业务逻辑".encode(), merged)
        self.assertEqual(config_setup.batch_hint(merged), merged)
        with self.assertRaises(ValueError):
            config_setup.batch_hint(b"<!-- cost-router:batch:start -->")

    def test_external_change_during_render_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            config = home / ".codex/config.toml"
            config.parent.mkdir()
            config.write_text('custom = "before"\n')
            render = config_setup._render

            def concurrent_render(target, planner):
                result = render(target, planner)
                config.write_text('custom = "external update"\n')
                return result

            config_setup._render = concurrent_render
            try:
                with self.assertRaisesRegex(RuntimeError, "发生变化"):
                    config_setup.prepare(home)
            finally:
                config_setup._render = render
            self.assertEqual(config.read_text(), 'custom = "external update"\n')

    def test_explicit_planner_models_and_rejects_unknown(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            config_setup.prepare(home, planner="gpt-6.3-astra")
            parsed = tomllib.loads((home / ".codex/config.toml").read_text())
            self.assertEqual(parsed["model"], "gpt-6.3-astra")
            self.assertEqual(parsed["agents"]["max_concurrent_threads_per_session"], 3)
            self.assertEqual(parsed["agents"]["max_depth"], 1)
            with self.assertRaises(ValueError):
                config_setup.prepare(home, planner="other-model")

    def test_symlinked_missing_parent_is_rejected_before_reads(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            home = base / "home"
            home.mkdir()
            outside = base / "outside"
            outside.mkdir()
            (home / ".codex").symlink_to(outside, target_is_directory=True)
            sentinel = outside / "config.toml"
            sentinel.write_text("secret = true\n")
            with self.assertRaises(ValueError):
                config_setup.prepare(home)
            self.assertEqual(sentinel.read_text(), "secret = true\n")

    def test_repeated_install_is_idempotent_and_merges(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            cfg = home / ".codex/config.toml"
            cfg.parent.mkdir()
            cfg.write_text('model = "old"\ncustom = "keep"\n[agents]\nmax_depth = 7\ncustom_agent = true\n')
            market = home / ".agents/plugins/marketplace.json"
            market.parent.mkdir(parents=True)
            market.write_text(json.dumps({"name":"personal-local", "plugins":[{"name":"other","source":{"source":"local","path":"x"}}, {"name":"multi-model-router","old":True}]}))
            returned = config_setup.prepare(home)
            before = {p.relative_to(home): p.read_bytes() for p in home.rglob('*') if p.is_file() and '.bak.' not in p.name and p.name != '.routing-setup.lock'}
            self.assertEqual(returned, market)
            config_setup.prepare(home)
            after = {p.relative_to(home): p.read_bytes() for p in home.rglob('*') if p.is_file() and '.bak.' not in p.name and p.name != '.routing-setup.lock'}
            self.assertEqual(before, after)
            parsed = tomllib.loads(cfg.read_text())
            self.assertEqual(parsed['model'], 'gpt-6.2-sol')
            self.assertEqual(parsed['custom'], 'keep')
            self.assertEqual(parsed['agents']['max_depth'], 1)
            self.assertTrue(parsed['agents']['custom_agent'])
            m = json.loads(market.read_text())
            self.assertEqual([p['name'] for p in m['plugins']], ['other', 'multi-model-router'])
            self.assertEqual(m['plugins'][-1]['source']['path'], './.codex/local-plugins/multi-model-router')

    def test_bad_marketplace_preserves_config(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            cfg = home / '.codex/config.toml'
            cfg.parent.mkdir()
            cfg.write_text('custom = "untouched"\n')
            market = home / '.agents/plugins/marketplace.json'
            market.parent.mkdir(parents=True)
            market.write_text('{ broken')
            with self.assertRaises(Exception):
                config_setup.prepare(home)
            self.assertEqual(cfg.read_text(), 'custom = "untouched"\n')

    def test_backup_config_only_targets_existing_config(self):
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            self.assertIsNone(config_setup.backup_config(home))
            cfg = home / '.codex/config.toml'
            cfg.parent.mkdir()
            cfg.write_text('x = 1\n')
            backup = config_setup.backup_config(home)
            self.assertEqual(backup.read_text(), cfg.read_text())
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)


if __name__ == '__main__':
    unittest.main()
