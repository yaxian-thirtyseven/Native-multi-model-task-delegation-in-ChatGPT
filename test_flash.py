import io
import json
import os
from pathlib import Path
import runpy
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

main = runpy.run_path(str(Path(__file__).parent / "plugins/multi-model-router/skills/cost-router/scripts/flash.py"))["main"]
code_enabled = main.__globals__["code_enabled"]


class FlashTests(unittest.TestCase):
    def invoke(self, mode, prompt):
        stdout = io.BytesIO()
        stderr = io.StringIO()
        with patch("sys.stdin", SimpleNamespace(buffer=io.BytesIO(prompt))), \
                patch("sys.stdout", SimpleNamespace(buffer=stdout)), patch("sys.stderr", stderr):
            rc = main([mode])
        return rc, stdout.getvalue(), json.loads(stderr.getvalue())

    @patch("http.client.HTTPSConnection")
    def test_disabled_and_invalid_inputs_do_not_load_key_or_connect(self, https):
        with patch.dict(main.__globals__, {"protected_key": lambda: self.fail("credential read"),
                                           "code_enabled": lambda: False}):
            self.assertEqual(self.invoke("--sanitized-code", b"def f(): pass")[2]["reason"], "code_not_enabled")
            self.assertEqual(self.invoke("--public", b"\xff")[2]["reason"], "invalid_utf8")
            self.assertEqual(self.invoke("--public", b"x" * 4001)[2]["reason"], "input_too_large")
            self.assertEqual(self.invoke("--unknown", b"x")[2]["reason"], "invalid_mode")
        https.assert_not_called()

    @patch("http.client.HTTPSConnection")
    def test_obvious_sensitive_values_blocked(self, https):
        with patch.dict(main.__globals__, {"code_enabled": lambda: True}):
            for prompt in [b"password='private'", b'API_KEY="private"', b"x@y.example",
                           b"/home/example/path", b"C:\\Users\\example",
                           b"Bearer abcdef123456", b"sk-abcdefghijklmnop",
                           b"13812345678", b"ssh://example:private@example.invalid"]:
                with self.subTest(prompt=prompt):
                    rc, stdout, metadata = self.invoke("--sanitized-code", prompt)
                    self.assertEqual((rc, stdout, metadata["reason"]), (2, b"", "sensitive_input"))
            self.assertEqual(self.invoke("--sanitized-code", b"x" * 6001)[2]["reason"], "input_too_large")
        https.assert_not_called()

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "fixture-credential"})
    @patch("http.client.HTTPSConnection")
    def test_code_request_and_metadata(self, https):
        conn = https.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({
            "model": "server-controlled", "usage": {
                "prompt_tokens": 18, "completion_tokens": True, "total_tokens": "server-controlled",
            },
            "choices": [{"finish_reason": "stop", "message": {"content": "fixture-reply"}}],
        }).encode()
        prompt = b"@decorate\ndef f(left, right):\n    return left @ right"
        with patch.dict(main.__globals__, {"code_enabled": lambda: True}):
            rc, output, metadata = self.invoke("--sanitized-code", prompt)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(output), {"untrusted_text": "fixture-reply"})
        self.assertEqual(metadata, {
            "status": "ok", "model": "deepseek-flash", "task_category": "sanitized-code",
            "http_status": 200, "reason": None, "prompt_tokens": 18,
            "completion_tokens": None, "total_tokens": None,
        })
        https.assert_called_once_with("api.deepseek.com", timeout=25)
        conn.request.assert_called_once()
        self.assertEqual(conn.request.call_args.args, ("POST", "/chat/completions"))
        body = json.loads(conn.request.call_args.kwargs["body"])
        self.assertEqual(body["messages"][-1]["content"], prompt.decode())
        self.assertEqual(body["max_tokens"], 2048)
        self.assertNotIn("fixture-credential", str(body))

    @patch("http.client.HTTPSConnection")
    def test_protected_fallback_without_redirect_or_retry(self, https):
        conn = https.return_value
        conn.getresponse.return_value.status = 302
        with patch.dict(os.environ, {}, clear=True), patch.dict(main.__globals__, {
            "protected_key": lambda: "fixture-credential",
        }):
            rc, stdout, metadata = self.invoke("--public", b"public text")
        self.assertEqual((rc, stdout, metadata["reason"]), (2, b"", "http_error"))
        self.assertEqual(metadata["http_status"], 302)
        self.assertEqual(conn.request.call_args.kwargs["headers"]["Authorization"],
                         "Bearer fixture-credential")
        self.assertEqual(json.loads(conn.request.call_args.kwargs["body"])["max_tokens"], 1024)
        conn.request.assert_called_once()
        conn.close.assert_called_once()

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "fixture-credential"})
    @patch("http.client.HTTPSConnection")
    def test_result_with_credential_is_blocked(self, https):
        response = https.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = (
            b'{"choices":[{"finish_reason":"stop","message":{"content":"fixture-credential"}}]}'
        )
        rc, stdout, metadata = self.invoke("--public", b"public text")
        self.assertEqual((rc, stdout, metadata["reason"]), (2, b"", "invalid_response"))
        self.assertNotIn("fixture-credential", str(metadata))

    def test_code_opt_in_requires_empty_owned_private_regular_file(self):
        with tempfile.TemporaryDirectory() as td, patch.object(Path, "home", return_value=Path(td)):
            marker = Path(td) / ".codex/flash-sanitized-code.enabled"
            marker.parent.mkdir()
            self.assertFalse(code_enabled())
            marker.touch(mode=0o600)
            self.assertTrue(code_enabled())
            marker.chmod(0o644)
            self.assertFalse(code_enabled())
            marker.chmod(0o600)
            marker.write_bytes(b"unexpected")
            self.assertFalse(code_enabled())
            marker.unlink()
            other = marker.with_name("other")
            other.touch(mode=0o600)
            marker.symlink_to(other)
            self.assertFalse(code_enabled())
