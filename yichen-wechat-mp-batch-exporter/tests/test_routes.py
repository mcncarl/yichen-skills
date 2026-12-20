"""Offline route and packaging tests. Never use real articles or an API key."""
import contextlib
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

    def test_offline_doctor(self):
        check = subprocess.run([sys.executable, "-IB", str(ROOT / "scripts/doctor.py")],
                               text=True, capture_output=True)
        info = json.loads(check.stdout)
        self.assertEqual(check.returncode, 0)
        self.assertTrue(info["ok"])
        self.assertFalse(info["network_checked"])
        self.assertFalse(info["paid_services_checked"])
        self.assertEqual(info["batch_options"], ["buyout", "api"])

    def test_old_downloads_are_retired(self):
        for args in [[URL], ["--read", URL], [URL, URL], ["--file", "urls.txt"],
                     ["--batch", "--mode", "api"], ["--bat"], ["--mode", "paid"]]:
            with self.subTest(args=args):
                code, info = self.invoke(*args)
                self.assertEqual((code, info["status"]), (2, "rejected"))
                self.assertTrue(info["reader"].endswith("/yichen-wechat-reader"))
                self.assertFalse(info["files_written"] or info["submitted"] or info["charged"])
                self.assertNotIn(URL, json.dumps(info))
                self.assertNotIn("urls.txt", json.dumps(info))

    def test_only_one_reader_skill(self):
        self.assertFalse((ROOT / "SKILL.md").exists())
        package = ROOT.parent / "yichen-wechat-reader"
        self.assertIn("name: yichen-wechat-reader", (package / "SKILL.md").read_text())
        self.assertTrue((package / "scripts/read.py").is_file())

    def test_local_analysis_keeps_counts_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            history = Path(folder) / "history.json"
            record = {"url": URL, "msgid": 1, "itemidx": 1,
                      "raw": {"copyright_type": 1, "copyright_stat": 1}}
            history.write_text(json.dumps([record, record, {"url": URL + "2", "msgid": 1, "itemidx": 2}]))
            output = Path(folder) / "summary"
            result = subprocess.run([sys.executable, "-IB", str(ROOT / "scripts/analyze_history.py"),
                                     "--history-json", str(history), "--output-dir", str(output)],
                                    check=True, text=True, capture_output=True)
            counts = json.loads(result.stdout)
            self.assertEqual(counts["publish_groups"], 1)
            self.assertEqual(counts["unique_urls"], 2)
            self.assertEqual(counts["original_articles"], 1)
            self.assertEqual(counts["duplicate_records_removed"], 1)
            self.assertTrue((output / "history.summary.md").exists())


if __name__ == "__main__":
    unittest.main()
