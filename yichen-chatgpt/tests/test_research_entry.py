"""One public Skill handles research and project collaboration."""
import re
import unittest
from pathlib import Path

CURRENT = Path(__file__).resolve().parents[1]
CANONICAL = "yichen-chatgpt"


class ResearchEntry(unittest.TestCase):
    def test_current_name_and_discovery(self):
        self.assertEqual(CURRENT.name, CANONICAL)
        entry = (CURRENT / "SKILL.md").read_text(encoding="utf-8")
        metadata = entry.split("---")[1]
        self.assertIn("name: " + CANONICAL + "\n", metadata)
        for term in ("ChatGPT Pro", "Codex", "网页调研", "代码审查"):
            self.assertIn(term, metadata)
        info = (CURRENT / "agents/openai.yaml").read_text(encoding="utf-8")
        self.assertIn("ChatGPT Research & Code Collaboration", info)
        self.assertIn("$" + CANONICAL + " ", info)
        self.assertNotIn("allow_implicit_invocation: false", info)
        guide = (CURRENT / "README.md").read_text(encoding="utf-8")
        self.assertIn("ChatGPT 网页调研与代码协作", guide)
        installs = re.findall(r"--skill ([-a-z]+)", guide)
        self.assertTrue(installs)
        self.assertEqual(set(installs), {CANONICAL})
        examples = (CURRENT / "examples/routing-prompts.md").read_text(encoding="utf-8")
        self.assertIn("$" + CANONICAL + " ", examples)
        self.assertEqual(list(CURRENT.rglob("SKILL.md")), [CURRENT / "SKILL.md"])

    def test_one_install_target(self):
        guide = (CURRENT / "README.md").read_text(encoding="utf-8")
        names = re.findall(r"\$([a-z][a-z-]+)", guide)
        self.assertEqual(set(names), {CANONICAL})
        if (CURRENT.parent / ".github/workflows/research-skills.yml").exists():
            self.assertEqual([p.parent for p in CURRENT.parent.glob("*chatgpt*/SKILL.md")], [CURRENT])

    def test_modes_and_route_boundaries(self):
        entry = (CURRENT / "SKILL.md").read_text(encoding="utf-8")
        for mode in ("research", "code", "hybrid", "review", "local-only"):
            self.assertIn("`" + mode + "`", entry)
        self.assertIn("No automatic browser fallback", entry)
        self.assertIn("hidden Ego", entry)
        self.assertNotIn("in-app browser first", entry)

    def test_official_web_research_and_report(self):
        entry = (CURRENT / "SKILL.md").read_text(encoding="utf-8")
        route = (CURRENT / "references/research.md").read_text(encoding="utf-8")
        self.assertIn("ChatGPT 网页调研", entry.split("---")[1])
        self.assertIn("Do not open the workspace", entry)
        self.assertIn("report.md", entry)
        for name in ("raw-response.redacted.md", "citations.md", "session-manifest.md", "report.md"):
            self.assertIn(name, route)
        self.assertIn("by default", route)
        self.assertIn("first-party Web Search", route)
        self.assertIn("Pure research does not start", route)


if __name__ == "__main__":
    unittest.main()
