#!/usr/bin/env python3
import json
import re
import shlex
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")
ROUTES = json.loads((ROOT / "tests" / "routes.json").read_text(encoding="utf-8"))
HANDOFF = (ROOT / "references" / "handoff-contract.md").read_text(encoding="utf-8")


def example(document, lang):
    return document.split("```" + lang + "\n", 1)[1].split("\n```", 1)[0]


class BookmarksExportContractTest(unittest.TestCase):
    def test_frontmatter_and_resources(self):
        match = re.match(r"^---\n(.*?)\n---\n", SKILL, re.S)
        self.assertIsNotNone(match)
        keys = {
            line.split(":", 1)[0]
            for line in match.group(1).splitlines()
            if line and not line.startswith(" ")
        }
        self.assertEqual(keys, {"name", "description"})
        self.assertIn("name: yichen-bookmarks-export", match.group(1))
        for platform in ("小红书", "抖音", "X/Twitter"):
            self.assertIn(platform, match.group(1))
        self.assertTrue((ROOT / "references" / "handoff-contract.md").is_file())
        self.assertTrue((ROOT / "references" / "chrome-collections.md").is_file())
        for script in (
            "chrome_collectors.mjs",
            "export_x_links.py",
            "validate_link_file.py",
        ):
            self.assertTrue((ROOT / "scripts" / script).is_file())

    def test_static_safety_gates(self):
        required = [
            "当轮授权",
            "不得执行搜索或发现",
            "不得下载媒体、正文、字幕或附件",
            "不得调用 `$yichen-content-archive`",
            "不得再次调用 `$yichen-bookmarks-export`",
            "<SKILL_DIR>/scripts",
            "download_authorized_this_turn",
            "不删除文件",
        ]
        for marker in required:
            self.assertIn(marker, SKILL)
        self.assertNotIn("social-bookmarks-exporter", SKILL)

    def test_integrated_execution_route(self):
        execution_modes = {
            row["execution"]
            for row in ROUTES
            if "execution" in row
        }
        self.assertEqual(execution_modes, {"integrated"})
        for row in ROUTES:
            if not row["authorized_this_turn"]:
                self.assertEqual(row["decision"], "ask_authorization")
            if row["requested_action"] == "export_and_download":
                self.assertEqual(row["decision"], "export_only")
                self.assertFalse(row["download_authorized"])
            if row["requested_action"] == "search_bookmarks":
                self.assertEqual(row["decision"], "reject")

    def test_handoff_authorizes_only_bookmark_export(self):
        handoff = json.loads(example(HANDOFF, "json"))
        self.assertEqual(handoff["handoff_version"], "yichen-content-handoff/v1")
        self.assertEqual(handoff["producer_skill"], "yichen-bookmarks-export")
        self.assertEqual(handoff["operation"], "bookmark_export")
        self.assertEqual(handoff["scope"]["input_kind"], "private_bookmarks")
        self.assertIs(handoff["scope"]["discovery_performed"], False)
        self.assertIs(handoff["authorization"]["private_read_authorized_this_turn"], True)
        self.assertIs(handoff["authorization"]["download_authorized_this_turn"], False)
        self.assertIs(handoff["authorization"]["authorization_not_transferable"], True)
        self.assertEqual(handoff["next_step"]["action"], "content_archive_available")
        self.assertIs(handoff["next_step"]["requires_explicit_user_request"], True)
        self.assertNotRegex(json.dumps(handoff), r"https?://")
        self.assertNotIn("bounded_site", HANDOFF)
        self.assertNotIn("save --input-file", SKILL)
        summary = json.loads(example(SKILL, "json"))
        for key in ("producer_skill", "operation", "authorization", "next_step"):
            self.assertEqual(summary[key], handoff[key])
        for key, value in summary["scope"].items():
            self.assertEqual(handoff["scope"][key], value)

    def test_archive_preview_uses_the_exported_link_list(self):
        handoff = json.loads(example(HANDOFF, "json"))
        artifact, = handoff["artifacts"]
        self.assertEqual(artifact["kind"], "url_list")
        self.assertEqual(artifact["count"], handoff["counts"]["success"])
        self.assertTrue(artifact["path"].endswith(".txt"))
        command = example(HANDOFF, "bash")
        self.assertEqual(shlex.split(command), [
            "python3", "ARCHIVE_DIR/scripts/archive.py", "save", "--from", artifact["path"], "--preview",
        ])


if __name__ == "__main__":
    unittest.main()
