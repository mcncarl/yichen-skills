"""Offline route and packaging tests. Never use real articles or an API key."""
import contextlib
import csv
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("wechat_public_entry", ROOT / "scripts/download_urls.py")
entry = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(entry)
URL = "https://mp.weixin.qq.com/s/AbCdEfGhIjKlMnOpQrSt"
BODY = """<html><body><h1 id="activity-name">=Example</h1>
<div id="js_content"><p>一段用于验证文章成功保存和导出的小样本。正文会保留在本地，全文超过三十个字。</p></div></body></html>"""


class Routes(unittest.TestCase):
    def invoke(self, *argv):
        out = io.StringIO()
        with mock.patch("socket.socket", side_effect=AssertionError("unexpected network")), \
                mock.patch.object(sys, "argv", ["download_urls.py", *argv]), \
                contextlib.redirect_stdout(out):
            code = entry.main()
        return code, json.loads(out.getvalue())

    def test_options_before_reading_inputs(self):
        with tempfile.TemporaryDirectory() as root:
            code, info = self.invoke("--batch", "--file", "does-not-exist.txt", "--output-dir", root, URL)
            self.assertEqual(code, 0)
            self.assertEqual(info["status"], "choice_required")
            self.assertEqual([o["id"] for o in info["options"]], ["buyout", "api"])
            self.assertNotIn(URL, json.dumps(info))
            self.assertFalse(info["charged"])
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_hand_off_only_for_both_choices(self):
        for mode, domain in [("buyout", "yichen.ai"), ("api", "socialbatchapi.com")]:
            with self.subTest(mode=mode):
                code, info = self.invoke("--mode", mode, "--file", "/missing", URL)
                self.assertEqual(code, 0)
                self.assertEqual(info["status"], "handoff")
                self.assertFalse(info["charged"])
                self.assertFalse(info["submitted"])
                self.assertEqual(info["option"]["id"], mode)
                self.assertIn(domain, info["option"]["url"])
                self.assertNotIn(URL, json.dumps(info))

    def test_invalid_never_upgrades(self):
        for args in [[], ["--batch", "--mode", "free"], ["https://example.org/invalid"],
                     ["--api-base", "https://example.org"], ["--relay-fallback", URL],
                     ["--sleep", "0", URL], ["--timeout", "0", URL]]:
            with self.subTest(args=args):
                code, info = self.invoke(*args)
                self.assertEqual(code, 2)
                self.assertEqual(info["status"], "rejected")
                self.assertNotIn("option", info)
                self.assertNotIn("example.org", json.dumps(info))

    def test_direct_free_and_index(self):
        reader = entry.reader
        for fmt, suffix in [("markdown", ".md"), ("html", ".html"), ("json", ".json"), ("text", ".txt")]:
            with self.subTest(fmt=fmt), tempfile.TemporaryDirectory() as root, \
                    mock.patch.object(reader, "fetch_direct",
                                      return_value=(BODY, reader.extract_page(BODY))) as fetch, \
                    mock.patch.object(reader, "fetch_relay", side_effect=AssertionError) as relay:
                target = Path(root) / "result"
                code, info = self.invoke("--output-dir", str(target), "--format", fmt, URL)
                self.assertEqual((code, info["status"], info["mode"]), (0, "completed", "free"))
                self.assertFalse(info["charged"])
                self.assertEqual(info["success_count"], 1)
                self.assertEqual(info["failure_count"], 0)
                self.assertEqual(fetch.call_count, 1)
                relay.assert_not_called()
                with Path(info["index_csv"]).open(encoding="utf-8-sig") as stream:
                    row, = csv.DictReader(stream)
                self.assertEqual(row["source_url"], URL)
                self.assertEqual(row["title"], "'=Example")
                content = target / row["path"]
                self.assertEqual(content.suffix, suffix)
                self.assertIn("一段用于验证", content.read_text(encoding="utf-8"))
                self.assertFalse(json.loads(Path(info["summary_path"]).read_text())["settings"]["relay_fallback_enabled"])

    def test_list_dedup_and_partial_without_paid_fallback(self):
        reader = entry.reader
        with tempfile.TemporaryDirectory() as root, \
                mock.patch.object(reader, "fetch_direct", return_value=(BODY, reader.extract_page(BODY))) as fetch, \
                mock.patch.object(reader, "fetch_relay", side_effect=AssertionError) as relay:
            inputs = Path(root) / "input.txt"
            inputs.write_text(f"# test\n{URL}\nhttps://example.org/invalid\n{URL}\n", encoding="utf-8")
            code, info = self.invoke("--file", str(inputs), "--mode", "free", "--output-dir", root)
            self.assertEqual((code, info["status"]), (1, "partial"))
            self.assertFalse(info["charged"])
            self.assertNotIn("option", info)
            self.assertEqual(info["counts"]["skipped"], 1)
            self.assertEqual(info["success_count"], 1)
            self.assertEqual(info["failure_count"], 1)
            self.assertEqual(len(json.loads(Path(info["errors_json"]).read_text())), 1)
            self.assertNotEqual(Path(info["output_dir"]), Path(root))
            self.assertEqual(fetch.call_count, 1)
            relay.assert_not_called()

    def test_read_only_and_failed_fetch(self):
        reader = entry.reader
        with mock.patch.object(reader, "allocate_run_dir", side_effect=AssertionError) as allocate, \
                mock.patch.object(reader, "fetch_direct", return_value=(BODY, reader.extract_page(BODY))), \
                mock.patch.object(reader, "fetch_relay", side_effect=AssertionError) as relay:
            code, info = self.invoke("--read", URL + "?scene=3")
            self.assertEqual((code, info["status"], info["mode"]), (0, "success", "free"))
            self.assertFalse(info["files_written"])
            self.assertEqual(info["canonical_url"], URL)
            self.assertEqual(info["sanitization"]["dropped_query_param_count"], 1)
            self.assertIn("一段用于验证", info["article"]["markdown"])
            self.assertNotIn("scene=3", json.dumps(info))
            allocate.assert_not_called()
            relay.assert_not_called()
        with mock.patch.object(reader, "fetch_direct", side_effect=reader.FetchError("verification_required")), \
                mock.patch.object(reader, "fetch_relay", side_effect=AssertionError) as relay:
            code, info = self.invoke("--read", URL)
            self.assertEqual((code, info["status"], info["mode"]), (1, "failed", "free"))
            self.assertFalse(info["charged"])
            self.assertNotIn("options", info)
            relay.assert_not_called()

    def test_read_rejects_ambiguous_input_and_limits(self):
        for args in [("--read", URL, URL), ("--read", "--batch"), ("--read", "--output-dir", ".", URL),
                     ("--read", "--mode", "api", URL), ("--limit", "1", URL, URL)]:
            code, info = self.invoke(*args)
            self.assertEqual((code, info["status"]), (2, "rejected"))

    def test_offline_doctor(self):
        check = subprocess.run([sys.executable, "-IB", str(ROOT / "scripts/doctor.py")],
                               text=True, capture_output=True)
        info = json.loads(check.stdout)
        self.assertEqual(check.returncode, 0)
        self.assertTrue(info["ok"])
        self.assertFalse(info["network_checked"])
        self.assertFalse(info["paid_services_checked"])
        self.assertEqual(info["batch_options"], ["buyout", "api"])

    def test_reader_matches_archive_skill(self):
        canonical = ROOT.parent / "yichen-content-archive/scripts/wechat_known_url.py"
        if not canonical.exists():
            self.skipTest("Standalone package")
        self.assertEqual(canonical.read_bytes(), (ROOT / "scripts/_public_articles.py").read_bytes())


if __name__ == "__main__":
    unittest.main()
