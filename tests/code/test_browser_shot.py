#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""browser_shot 共享离线截图后端的驱动选择、降级与单会话 DOM 回归。"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import browser_shot as bs  # noqa: E402
import topic_poster as tp  # noqa: E402


class CaptureHtmlRoutingTests(unittest.TestCase):
    def test_playwright_missing_uses_cli(self):
        with tempfile.TemporaryDirectory() as td:
            hp, pp = Path(td) / "a.html", Path(td) / "a.png"
            hp.write_text("<html></html>", encoding="utf-8")

            def fake_cli(*a, **kw):
                Path(a[2]).write_bytes(b"PNG" + b"0" * 200)
                return {"driver": "chrome-cli", "dom": "<html></html>"}

            with mock.patch.object(bs, "which_chrome", return_value="/fake/chrome"), \
                    mock.patch.object(bs, "_try_playwright", return_value=None), \
                    mock.patch.object(bs, "_chrome_cli", side_effect=fake_cli) as cli:
                r = bs.capture_html(hp, pp, 100, 80, with_dom=True)
        self.assertEqual(r["driver"], "chrome-cli")
        self.assertIn("dom", r)

    def test_playwright_error_default_raises_without_cli(self):
        with mock.patch.object(bs, "which_chrome", return_value="/fake/chrome"), \
                mock.patch.object(bs, "_try_playwright",
                                  side_effect=RuntimeError("pw failed")), \
                mock.patch.object(bs, "_chrome_cli") as cli:
            with self.assertRaises(RuntimeError):
                bs.capture_html("/tmp/a.html", "/tmp/should-not-create-bshot.png", 100, 80)
        cli.assert_not_called()

    def test_playwright_error_falls_back_to_cli_when_allowed(self):
        with tempfile.TemporaryDirectory() as td:
            pp = Path(td) / "ok.png"

            def fake_cli(*a, **kw):
                pp.write_bytes(b"PNG" + b"0" * 200)
                return {"driver": "chrome-cli"}

            with mock.patch.object(bs, "which_chrome", return_value="/fake/chrome"), \
                    mock.patch.object(bs, "_try_playwright",
                                      side_effect=RuntimeError("pw launch failed")), \
                    mock.patch.object(bs, "_chrome_cli", side_effect=fake_cli):
                r = bs.capture_html(Path(td) / "a.html", pp, 100, 80, allow_cli_fallback=True)
        self.assertEqual(r["driver"], "chrome-cli")
        self.assertIn("pw launch failed", r["playwright_error"])


class BrowserShotPlaywrightRealTests(unittest.TestCase):
    def test_single_session_waits_for_fit_script_and_captures_exact_scale(self):
        try:
            import playwright.sync_api  # noqa: F401
        except ImportError:
            self.skipTest("未安装 playwright")
        chrome = bs.which_chrome()
        if not chrome:
            self.skipTest("本机无 Chrome")
        html_doc = (
            '<!doctype html><html data-fit-done="0" data-overflow=""><head>'
            '<style>html,body{margin:0;width:200px;height:120px;overflow:hidden;background:#fff}</style>'
            '</head><body><script>'
            'window.addEventListener("load",()=>{setTimeout(()=>{'
            'document.documentElement.setAttribute("data-overflow","x|y");'
            'document.documentElement.setAttribute("data-fit-done","1");},50);});'
            '</script></body></html>'
        )
        with tempfile.TemporaryDirectory() as td:
            hp, pp = Path(td) / "p.html", Path(td) / "p.png"
            hp.write_text(html_doc, encoding="utf-8")
            r = bs.capture_html(hp, pp, 200, 120, scale=2, chrome_hint=chrome,
                                with_dom=True, wait_js=tp.FIT_READY_JS, timeout=20)
        self.assertEqual(r["driver"], "playwright")
        self.assertIn('data-fit-done="1"', r["dom"])
        self.assertIn('data-overflow="x|y"', r["dom"])


if __name__ == "__main__":
    unittest.main()
