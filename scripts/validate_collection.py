"""Offline integrity checks for the published catalog, its links and the handoffs between Skills."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/yichen-grok-consult"
READMES = {"README.md": "standalone skills", "README.zh.md": "个独立 Skill"}
RESEARCH = "https://github.com/mcncarl/yichen-research-skill"
RETIRED = ("yichen-unified-search", "yichen-web-research", "yichen-chatgpt", "yichen-mac-wechat-dual-open",
           "yichen-wecom-operations", "yichen-wechat-mp-batch-exporter")
# Rules that keep each companion inside its own job.
MEDIA = {
    "yichen-content-archive": ("known_collection", "登录态只作后备", "先用 Research 的 `save`"),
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
            self.assertFalse((ROOT / folder).exists(), folder)
        allowed = {ROOT / name for name in READMES} | {ROOT / "THIRD_PARTY_NOTICES.md", Path(__file__).resolve()}
        for path in ROOT.rglob("*"):
            if (path.suffix not in {".md", ".py", ".mjs", ".json", ".yaml", ".yml"} or path in allowed
                    or ".git" in path.relative_to(ROOT).parts):
                continue
            text = read(path)
            for folder in RETIRED:
                self.assertNotRegex(text, rf"(?<![\w-]){folder}(?![\w-])", str(path))

    def test_companions_keep_their_boundaries(self):
        for name, required in MEDIA.items():
            text = read(ROOT / name / "SKILL.md")
            for marker in required:
                self.assertIn(marker, text, name)
            self.assertIn(RESEARCH, text, name)
            for path in (ROOT / name).rglob("*.py"):
                ast.parse(read(path), filename=str(path))
        contracts = [read(ROOT / name / "references/handoff-contract.md")
                     for name in ("yichen-content-archive", "yichen-bookmarks-export")]
        self.assertEqual(*contracts)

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
