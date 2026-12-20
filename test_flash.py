import json
import os
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

ask = runpy.run_path(str(Path(__file__).parent / "plugins/multi-model-router/skills/cost-router/scripts/flash.py"))["ask"]


class FlashTests(unittest.TestCase):
    @patch("http.client.HTTPSConnection")
    def test_private_or_unconfigured(self, https):
        with patch.dict(os.environ, {}, clear=True), patch.dict(ask.__globals__, {"protected_key": lambda: ""}):
            self.assertIsNone(ask("public"))
            os.environ["DEEPSEEK_API_KEY"] = "dummy"
            for text in ["", "x" * 4001, "dummy", "password=private", "/home/example", "a@b"]:
                self.assertIsNone(ask(text))
        https.assert_not_called()

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "dummy"})
    @patch("http.client.HTTPSConnection")
    def test_request(self, https):
        conn = https.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"choices":[{"finish_reason":"stop","message":{"content":"ok"}}]}'
        self.assertEqual(ask("public"), "ok")
        https.assert_called_once_with("api.deepseek.com", timeout=25)
        self.assertEqual(conn.request.call_args.args, ("POST", "/chat/completions"))
        body = json.loads(conn.request.call_args.kwargs["body"])
        self.assertEqual(body["model"], "deepseek-flash")
        self.assertNotIn("dummy", str(body))

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "dummy"})
    @patch("http.client.HTTPSConnection")
    def test_no_redirect_or_retry(self, https):
        conn = https.return_value
        conn.getresponse.return_value.status = 302
        self.assertIsNone(ask("public"))
        conn.request.assert_called_once()
        conn.close.assert_called_once()


    @patch("http.client.HTTPSConnection")
    def test_protected_fallback(self, https):
        conn = https.return_value
        conn.getresponse.return_value.status = 401
        with patch.dict(os.environ, {}, clear=True), patch.dict(ask.__globals__, {"protected_key": lambda: "dummy"}):
            self.assertIsNone(ask("public"))
        self.assertEqual(conn.request.call_args.kwargs["headers"]["Authorization"], "Bearer dummy")
        conn.request.assert_called_once()
