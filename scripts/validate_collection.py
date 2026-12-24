"""Offline integrity checks for the published catalog, its links and the handoffs between Skills."""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/yichen-grok-consult"
READMES = {"README.md": "standalone skills", "README.zh.md": "个独立 Skill"}
RESEARCH = "https://github.com/mcncarl/yichen-research-skill"
RETIRED = ("yichen-unified-search", "yichen-web-research", "yichen-chatgpt", "yichen-mac-wechat-dual-open",
           "yichen-wecom-operations", "yichen-wechat-mp-batch-exporter")
# Old addresses that people still open. GitHub cannot redirect a folder, so each keeps one short notice.
NOTICES = ("yichen-jianying-edit", "yichen-unified-search", "yichen-wechat-mp-batch-exporter")
# Rules that keep each companion inside its own job.
MEDIA = {
    "yichen-content-archive": ("--from", "--preview", "书面授权"),
    "yichen-asr": ("不负责搜索、下载或归档", "不得跨服务商重提", "`YICHEN_ASR_HOME`"),
    "yichen-bookmarks-export": ("当轮授权", "不得下载媒体、正文、字幕或附件", "导出授权不等于下载授权"),
}
# Shown as syntax in a guide, not links to files.
SAMPLE_LINKS = {"yichen-x-article-draft-uploader"}


def read(path):
    return path.read_text(encoding="utf-8")


class Collection(unittest.TestCase):
    def setUp(self):
        self.entries = sorted(path.parent.name for path in ROOT.glob("yichen-*/SKILL.md"))

    def test_catalog_matches_both_readmes(self):
        for name, label in READMES.items():
            text = read(ROOT / name)
            self.assertIn(f"**{len(self.entries)} {label}", text)
            for folder in self.entries:
                self.assertIn(f"](./{folder}/", text, name)
        for folder in self.entries:
            name = "x-article-draft-uploader" if folder == "yichen-x-article-draft-uploader" else folder
            body = read(ROOT / folder / "SKILL.md")
            self.assertRegex(body, rf"\A---\nname: {re.escape(name)}\n")
            self.assertNotIn("TODO:", body)

    def test_retired_entries_are_only_mentioned_as_history(self):
        for folder in RETIRED:
            self.assertEqual((ROOT / folder).exists(), folder in NOTICES, folder)
        allowed = {ROOT / name for name in READMES} | {ROOT / "THIRD_PARTY_NOTICES.md", Path(__file__).resolve()}
        for path in ROOT.rglob("*"):
            if (path.suffix not in {".md", ".py", ".mjs", ".json", ".yaml", ".yml"} or path in allowed
                    or ".git" in path.relative_to(ROOT).parts):
                continue
            text = read(path)
            for folder in RETIRED:
                self.assertNotRegex(text, rf"(?<![\w-]){folder}(?![\w-])", str(path))

    def test_notices_hold_one_short_page_and_nothing_to_install(self):
        for folder in NOTICES:
            self.assertEqual([path.name for path in (ROOT / folder).iterdir()], ["README.md"], folder)
            text = read(ROOT / folder / "README.md")
            self.assertLess(len(text), 600, folder)
            self.assertIn("已下架", text.splitlines()[0])
            # The first page is a plain notice. It names no product and points nowhere.
            self.assertEqual(bool(re.search(r"https?://", text)), folder != NOTICES[0], folder)

    def test_public_descriptions_address_the_reader(self):
        for path in ROOT.glob("**/SKILL.md"):
            self.assertNotRegex(read(path).split("---", 2)[1], "自用", str(path))

    def test_companions_keep_their_boundaries(self):
        for name, required in MEDIA.items():
            text = read(ROOT / name / "SKILL.md")
            for marker in required:
                self.assertIn(marker, text, name)
            self.assertIn(RESEARCH, text, name)
            for path in (ROOT / name).rglob("*.py"):
                ast.parse(read(path), filename=str(path))
        for folder in (*(ROOT / name for name in MEDIA), PLUGIN):
            with self.subTest(companion=folder.name):
                self.assertEqual(read(folder / "LICENSE"), read(ROOT / "LICENSE"))
                self.assertTrue(read(folder / "THIRD_PARTY_NOTICES.md").strip())

    def test_exported_bookmarks_can_be_previewed_offline_without_downloading(self):
        exporter = ROOT / "yichen-bookmarks-export/scripts"
        self.assertEqual([p.name for p in exporter.iterdir()], ["favorites.js"])
        names = re.findall(r'^      name: "([^"]+)"', read(exporter / "favorites.js"), re.M)
        archive = ROOT / "yichen-content-archive/scripts/archive.py"
        examples = {
            "douyin": "https://www.douyin.com/video/7012345678901234567",
            "xiaohongshu": "https://www.xiaohongshu.com/explore/0123456789abcdef01234567?xsec_token=sample&xsec_source=pc_collect",
            "x": "https://x.com/example/status/7100000000000000001",
        }
        self.assertEqual(len(names), len(examples))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            library = folder / "library"

            def run(script, *args):
                env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR") if key in os.environ}
                env.update(HOME=tmp, USERPROFILE=tmp)
                proc = subprocess.run([sys.executable, "-IB", "-X", "utf8", str(script), *args],
                                      cwd=tmp, env=env, text=True, encoding="utf-8", capture_output=True, timeout=15)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return json.loads(proc.stdout)

            for name, (platform, url) in zip(names, examples.items()):
                links = folder / f"{name}.txt"
                links.write_text(f"# collection: {name}\n# exported: 2026-12-24T00:00:00.000Z, 1 links, done\n{url}\n", encoding="utf-8")
                with self.subTest(platform=platform):
                    result = run(archive, "save", "--from", str(links), "--library", str(library), "--preview")
                    self.assertEqual(result["mode"], "offline_preview")
                    self.assertEqual(result["counts"], {"links": 1, "to_do": 1})
                    self.assertEqual(set(result["platforms"]), {platform})
            self.assertFalse(library.exists())

    def test_archive_refuses_out_of_scope_requests(self):
        scripts = ROOT / "yichen-content-archive/scripts"
        self.assertEqual({p.name for p in scripts.glob("*.py")}, {"archive.py"})
        self.assertFalse((scripts / "favorites.js").exists())
        with tempfile.TemporaryDirectory() as tmp:
            library = Path(tmp) / "library"
            urls = ["https://example.org/", "https://example.org/movie.mp4",
                    "https://www.xiaoyuzhoufm.com/episode/123456789012345678901234",
                    "https://www.youtube.com/watch?v=abcdefghijk",
                    "https://www.xiaohongshu.com/explore/0123456789abcdef01234567"]
            cmd = [sys.executable, "-IB", "-X", "utf8", str(scripts / "archive.py"),
                   "save", "--library", str(library), "--preview", *urls]
            result = json.loads(subprocess.check_output(cmd, cwd=tmp, timeout=15))
            self.assertEqual(result["counts"]["unsupported"], len(urls))
            self.assertEqual(result["platforms"], {})
            self.assertFalse(library.exists())

    def test_local_links_exist(self):
        for doc in ROOT.rglob("*.md"):
            parts = doc.relative_to(ROOT).parts
            if ".git" in parts or parts[0] in SAMPLE_LINKS:
                continue
            text = re.sub(r"```.*?```", "", read(doc), flags=re.S)
            for target in re.findall(r"(?<!`)\[[^\]]*\]\(([^)\s]+)\)", text):
                rel = target.strip("<>").split("#", 1)[0]
                if rel and not re.match(r"[a-z][a-z0-9+.-]*:", rel):
                    self.assertTrue((doc.parent / rel).exists(), f"{doc.relative_to(ROOT)}: {rel}")

    def test_plugin_is_self_contained_and_off_by_default(self):
        server = read(PLUGIN / "mcp/server.mjs")
        self.assertTrue((PLUGIN / "scripts/fxtwitter_search.py").is_file())
        self.assertIn('new URL("../scripts/fxtwitter_search.py", import.meta.url)', server)
        self.assertIn('required: ["query", "user_requested_grok"]', server)
        self.assertIn("allow_implicit_invocation: false", read(PLUGIN / "skills/yichen-grok-consult/agents/openai.yaml"))


if __name__ == "__main__":
    unittest.main()
