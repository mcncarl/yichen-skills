"""Exercise the bundled command with synthetic pages. No requests leave the test process."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.request

from test_parser import (FakeResponse, article_html, image_post_html, LONG_WITH_SECRETS,
                         LONG_CANONICAL, SHORT_CANONICAL, VERIFY_HTML, DELETED_HTML,
                         MIGRATED_HTML, PNG_BYTES, IMAGE_A, IMAGE_B)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "read.py"
spec = importlib.util.spec_from_file_location("read", SCRIPT)
entry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(entry)
reader = entry.article


class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "export"
        guard = patch.object(socket, "socket", side_effect=AssertionError("unexpected network"))
        guard.start()
        self.addCleanup(guard.stop)

    def call(self, *args, responses=()):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream), patch.object(reader, "open_request", side_effect=responses) as fetch:
            code = entry.main(list(args))
        result = json.loads(stream.getvalue())
        self.assertFalse(result["charged"])
        self.assertNotIn("SECRET", stream.getvalue())
        return code, result, [call.args[1] for call in fetch.call_args_list]

    def test_read_one_canonical_link_no_cookie_no_image_fetch(self):
        html = article_html(body='<img data-src="' + IMAGE_A + '">')
        code, result, reqs = self.call(LONG_WITH_SECRETS, responses=[FakeResponse(html)])
        self.assertEqual(code, 0)
        self.assertEqual([req.full_url for req in reqs], [LONG_CANONICAL])
        self.assertIsNone(reqs[0].get_header("Cookie"))
        self.assertEqual(result["article"]["image_count"], 1)
        self.assertFalse(result["article"]["images_downloaded"])
        self.assertNotIn("output", result)

    def test_batch_and_non_article_inputs_stop_before_network_or_writes(self):
        for inputs in ([], [SHORT_CANONICAL, SHORT_CANONICAL], ["--file", "list.txt"],
                       ["--batch"], ["--mode", "api"], ["--mode", "buyout"],
                       [SHORT_CANONICAL, "--relay-fallback"], [SHORT_CANONICAL, "--limit", "5"],
                       ["https://mp.weixin.qq.com/mp/profile_ext?action=home"],
                       ["https://mp.weixin.qq.com/mp/appmsgalbum"], ["https://example.org/?token=SECRET"],
                       [SHORT_CANONICAL + "\n" + SHORT_CANONICAL]):
            with self.subTest(inputs=inputs):
                code, result, requests = self.call(*inputs, "--output-dir", str(self.out))
                self.assertEqual(code, 1)
                self.assertFalse(result["ok"])
                self.assertFalse(requests)
                self.assertFalse(self.out.exists())

    def test_no_contact_on_bad_options(self):
        for opt in (["--images"], ["--timeout", "61"], ["--timeout", "SECRET"], ["--out", "unknown"]):
            code, result, reqs = self.call(SHORT_CANONICAL, *opt)
            self.assertEqual((code, result["reason"], reqs), (1, "invalid_arguments", []))

    def test_images_are_opt_in(self):
        code, result, requests = self.call(SHORT_CANONICAL, "--output-dir", str(self.out),
                                          responses=[FakeResponse(image_post_html())])
        self.assertEqual((code, len(requests), result["images_status"]), (0, 1, "not_requested"))
        self.assertEqual([p.name for p in self.out.iterdir()], ["article.md"])
        self.assertIn(SHORT_CANONICAL, Path(result["output"]).read_text(encoding="utf-8"))

    def test_save_images_and_report_partial(self):
        html = article_html(body=f'<img data-src="{IMAGE_A}"><img data-src="{IMAGE_B}">')
        code, result, requests = self.call(SHORT_CANONICAL, "--output-dir", str(self.out), "--images",
            responses=[FakeResponse(html), FakeResponse(PNG_BYTES, content_type="image/png"), socket.timeout()])
        self.assertEqual((code, result["status"], result["images_saved"]), (2, "partial", 1))
        self.assertEqual(result["failed_images"][0]["reason"], "image_timeout")
        self.assertEqual((self.out / "images/001.png").read_bytes(), PNG_BYTES)
        self.assertIn("images/001.png", (self.out / "article.md").read_text(encoding="utf-8"))
        self.assertEqual(len(requests), 3)
        self.assertTrue(all(req.get_header("Cookie") is None for req in requests))

    def test_image_only_post(self):
        img = FakeResponse(PNG_BYTES, content_type="image/png")
        code, result, _ = self.call(SHORT_CANONICAL, "--images", "--output-dir", str(self.out),
                                    responses=[FakeResponse(image_post_html())] + [img] * 6)
        self.assertEqual((code, result["article"]["content_type"]), (0, "image_post"))
        self.assertGreater(result["images_saved"], 0)
        self.assertEqual(result["images_status"], "complete")

    def test_offsite_image_not_requested(self):
        html = article_html(body=f'<img data-src="https://example.org/img.png"><img data-src="{IMAGE_A}">')
        code, result, reqs = self.call(SHORT_CANONICAL, "--output-dir", str(self.out), "--images",
                                      responses=[FakeResponse(html), FakeResponse(PNG_BYTES, content_type="image/png")])
        self.assertEqual((code, len(reqs)), (2, 2))
        self.assertEqual(result["failed_images"][0]["reason"], "image_host_not_allowed")

    def test_output_collision(self):
        self.out.mkdir()
        existing = self.out / "article.md"
        existing.write_text("keep", encoding="utf-8")
        code, result, reqs = self.call(SHORT_CANONICAL, "--output-dir", str(self.out))
        self.assertEqual((code, result["reason"], reqs), (1, "output_exists", []))
        self.assertEqual(existing.read_text(), "keep")

    def test_error_pages_never_fall_back(self):
        for html, reason in [(VERIFY_HTML, "blocked_or_verification"), (DELETED_HTML, "deleted_or_unavailable"),
                             (MIGRATED_HTML, "account_migrated")]:
            code, data, reqs = self.call(SHORT_CANONICAL, "--output-dir", str(self.out),
                                         responses=[FakeResponse(html)])
            self.assertEqual((code, data["reason"], len(reqs)), (1, reason, 1))
            self.assertFalse(self.out.exists())

    def test_redirects_restricted(self):
        handler = reader._ArticleRedirectHandler()
        for dest in ("https://example.org/article", "https://mp.weixin.qq.com/mp/verify"):
            with self.assertRaises(reader.FetchError):
                handler.redirect_request(urllib.request.Request(SHORT_CANONICAL), io.BytesIO(), 302, "", {}, dest)

    def test_isolated_interpreter_and_foreign_cwd(self):
        result = subprocess.run([sys.executable, "-IB", str(SCRIPT), "--file", "SECRET"],
                                cwd=self.tmp.name, capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["reason"], "invalid_arguments")
        self.assertNotIn("SECRET", result.stdout + result.stderr)
