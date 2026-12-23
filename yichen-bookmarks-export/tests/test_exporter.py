"""The instructions, the script and the finished list fit together. Runs offline without a browser."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "SKILL.md").read_text(encoding="utf-8")
READMES = {name: (ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "README.en.md")}
SCRIPT = (ROOT / "scripts/favorites.js").read_text(encoding="utf-8")


class ExporterTests(unittest.TestCase):
    def test_the_header_fits_every_client(self):
        header = GUIDE.split("---\n")[1]
        fields = dict(line.split(": ", 1) for line in header.strip().splitlines())
        self.assertEqual((set(fields), fields["name"]), ({"name", "description"}, "yichen-bookmarks-export"))
        self.assertLessEqual(len(fields["description"]), 1024)
        self.assertNotRegex(fields["description"], r"[<>]|: ")
        for platform in ("抖音", "小红书", "X 书签"):
            self.assertIn(platform, fields["description"])

    def test_one_script_does_everything(self):
        self.assertEqual([path.name for path in (ROOT / "scripts").iterdir()], ["favorites.js"])
        for text in (GUIDE, *READMES.values()):
            self.assertIn("scripts/favorites.js", text)

    def test_only_what_the_user_named_this_time_and_only_links(self):
        for rule in ("当轮授权", "用户这一次点名哪个平台，就只导出哪个", "导出授权不等于下载授权", "不得下载媒体、正文、字幕或附件",
                     "不要读 Cookie", "不要替用户过验证", "不要贴进对话"):
            self.assertIn(rule, GUIDE)

    def test_the_script_sends_nothing_and_reads_no_login(self):
        for means in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket", "EventSource", "postMessage", "new Image", "import(",
                      "eval(", "Function(", "cookie", "localStorage", "sessionStorage", "indexedDB", "credentials", ".src"):
            with self.subTest(means=means):
                self.assertNotIn(means, SCRIPT)

    def test_the_only_clicks_are_the_retry_button_and_the_download(self):
        self.assertEqual(sorted(re.findall(r"[\w?.()]+\.click\(\)", SCRIPT)), ["link.click()", "retry()?.click()"])
        self.assertNotIn("dispatchEvent", SCRIPT)

    def test_the_instructions_name_what_the_script_offers(self):
        for word in ("status", "count", "message", "expected"):
            self.assertRegex(SCRIPT, rf"\b{word}\b")
            self.assertIn(f"`{word}`", GUIDE)
        for status in ("running", "done", "stopped", "error"):
            self.assertIn(f'"{status}"', SCRIPT)
            self.assertIn(f"`{status}`", GUIDE)
        self.assertIn("window.__contentArchive.text()", GUIDE)
        self.assertRegex(SCRIPT, r"\n    text\(\) \{")
        self.assertRegex(SCRIPT, r"minutes: 60\b")
        self.assertIn("默认最多滚 60 分钟", GUIDE)

    def test_the_addresses_in_the_instructions_are_the_ones_the_script_accepts(self):
        pages = dict(re.findall(r'name: "([^"]+)".*?\n\s+page: "([^"\s]+)', SCRIPT))
        self.assertEqual(set(pages), {"抖音收藏", "小红书收藏", "X 书签"})
        for page in pages.values():
            self.assertIn(f"`{page}`", GUIDE)

    def test_the_list_carries_its_source_and_whether_it_is_complete(self):
        self.assertIn("`# collection: ${site.name}`", SCRIPT)
        self.assertIn("${found.size} links, ${state.status}`", SCRIPT)


if __name__ == "__main__":
    unittest.main()
