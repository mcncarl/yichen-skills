#!/usr/bin/env python3
import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")
ROUTE_REFERENCE = (ROOT / "references" / "platform-routes.md").read_text(
    encoding="utf-8"
)
ROUTES = json.loads((ROOT / "tests" / "routes.json").read_text(encoding="utf-8"))


class ContentArchiveContractTest(unittest.TestCase):
    def test_frontmatter_and_references(self):
        match = re.match(r"^---\n(.*?)\n---\n", SKILL, re.S)
        self.assertIsNotNone(match)
        keys = {
            line.split(":", 1)[0]
            for line in match.group(1).splitlines()
            if line and not line.startswith(" ")
        }
        self.assertEqual(keys, {"name", "description"})
        self.assertIn("name: yichen-content-archive", match.group(1))
        self.assertTrue((ROOT / "references" / "platform-routes.md").is_file())
        self.assertTrue((ROOT / "references" / "handoff-contract.md").is_file())
        self.assertTrue((ROOT / "references" / "xiaohongshu-bitable.md").is_file())

    def test_static_safety_gates(self):
        required = [
            "不得执行关键词搜索或开放式发现",
            "不得调用任何总路由",
            "不得再次调用 `$yichen-content-archive`",
            "不得自动读取私人收藏",
            "不得删除任何文件",
            "绝对不得操控微信客户端",
            "登录态只作后备",
            "取得用户当轮明确授权",
            "`XHS_COOKIE`",
            "`known_collection`",
            "Agent 禁止自动使用兼容 `--overwrite`",
            "discovery_performed: false",
            "--execute --preflight",
            "limit <= 100",
            "max-depth <= 3",
            "写入飞书多维表格",
        ]
        for marker in required:
            self.assertIn(marker, SKILL)

    def test_every_script_is_routed_and_every_routed_script_exists(self):
        scripts = {path.name for path in (ROOT / "scripts").glob("*.py")}
        self.assertEqual(
            scripts,
            {
                "douyin_download.py",
                "firecrawl_site.py",
                "known_media_download.py",
                "xiaohongshu_fetch.py",
                "xiaoyuzhou_opencli.py",
                "xiaoyuzhou_stepfun.py",
                "youtube_known_url.py",
            },
        )
        safety = (ROOT / "references" / "executor-safety.md").read_text(encoding="utf-8")
        for text in (SKILL, ROUTE_REFERENCE, safety):
            self.assertEqual(set(re.findall(r"\b([a-z_]+\.py)\b", text)) - {"asr_engine.py"}, scripts)

    def test_links_saved_by_research_are_handed_off(self):
        # These readers moved to Yichen Research, so this Skill must say where they went.
        handed = {row["platform"] for row in ROUTES if row["decision"] == "hand_off"}
        self.assertEqual(handed, {"wechat", "x", "weibo", "bilibili"})
        for text in (SKILL, ROUTE_REFERENCE):
            self.assertIn("https://github.com/mcncarl/yichen-research-skill", text)
        self.assertIn("npx skills add mcncarl/yichen-research-skill", SKILL)
        self.assertIn("yichen-research 的 save", SKILL.split("---")[1])

    def test_legacy_social_fetcher_skills_are_retired(self):
        for name in (
            "douyin-fetcher",
            "xiaohongshu-fetch",
            "yichen-douyin-fetcher",
            "yichen-xiaohongshu-fetch",
        ):
            legacy = ROOT.parent / name
            self.assertFalse(legacy.exists() or legacy.is_symlink(), str(legacy))

    def test_route_fixtures_are_closed(self):
        backend_markers = {
            "jina-reader": ("Jina Reader",),
            "web-reader": ("Web Reader",),
            "exact-url-file": ("URL 文件",),
            "xiaoyuzhou-stepfun": ("xiaoyuzhou_stepfun.py",),
            "xiaoyuzhou-opencli+xiaoyuzhou-stepfun": (
                "xiaoyuzhou_opencli.py",
                "xiaoyuzhou_stepfun.py",
            ),
            "xiaohongshu-known-url": ("xiaohongshu_fetch.py",),
            "douyin-known-url": ("douyin_download.py",),
            "public-media-known-url": ("known_media_download.py",),
            "youtube-known-url": ("youtube_known_url.py",),
            "firecrawl-v2-bounded-site": ("firecrawl_site.py",),
        }
        routable_decisions = {"route", "enumerate_then_route"}
        forbidden_branches = {
            "keyword-search",
            "channel",
            "recommend",
            "site-crawl",
            "cross-source-expand",
        }
        self.assertTrue(any(row["decision"] == "reject" for row in ROUTES))
        self.assertTrue(any(row["decision"] == "unsupported" for row in ROUTES))
        for row in ROUTES:
            if row["decision"] in routable_decisions:
                self.assertNotIn("route_skill", row)
                for marker in backend_markers[row["route_backend"]]:
                    self.assertIn(marker, ROUTE_REFERENCE)
                self.assertNotIn(row["allowed_branch"], forbidden_branches)
            else:
                self.assertNotIn("route_skill", row)
                self.assertNotIn("route_backend", row)

    def test_known_collection_is_exact_and_bounded(self):
        collection_rows = [
            row for row in ROUTES if row["input_kind"] == "known_collection"
        ]
        self.assertGreaterEqual(len(collection_rows), 5)
        for row in collection_rows:
            if row["decision"] == "enumerate_then_route":
                self.assertIn(
                    row["container_scope"], {"exact", "exact_bounded"}, row["case"]
                )
        container_kinds = {
            row["container_kind"]
            for row in collection_rows
            if "container_kind" in row
        }
        self.assertTrue(
            {
                "url_file",
                "youtube_playlist_url",
                "episode_url_file",
                "xiaoyuzhou_podcast",
                "bounded_site",
            }.issubset(container_kinds)
        )

    def test_required_known_url_platforms_are_covered(self):
        routed_platforms = {
            row["platform"]
            for row in ROUTES
            if row["decision"] in {"route", "enumerate_then_route"}
        }
        self.assertTrue(
            {
                "web",
                "xiaohongshu",
                "douyin",
                "youtube",
                "xiaoyuzhou",
            }.issubset(routed_platforms)
        )
        rejected_actions = {
            row["action"] for row in ROUTES if row["decision"] == "reject"
        }
        self.assertTrue({"search", "crawl", "expand_similar"}.issubset(rejected_actions))


if __name__ == "__main__":
    unittest.main()
