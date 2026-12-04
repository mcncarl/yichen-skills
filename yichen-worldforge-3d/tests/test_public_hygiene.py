"""Strict public hygiene & skill structure gate for `yichen-worldforge-3d`."""
from __future__ import annotations

import os
import re
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {"__pycache__", ".pytest_cache", "work", "dist", "build"}
TEXT_SUFFIXES = {".py", ".md", ".json", ".toml", ".txt", ".sh", ".yml", ".yaml", ".js", ".html", ""}

SECRET_AND_PATH_PATTERNS = [
    ("hardcoded_macos_user_path", re.compile(r"/Users/[A-Za-z0-9._-]+/")),
    ("hardcoded_windows_user_path", re.compile(r"[A-Za-z]:\\\\Users\\\\[A-Za-z0-9._-]+\\\\")),
    ("non_ascii_volume_label", re.compile(r"/Volumes/[^\x00-\x7F]+")),
    ("openai_or_api_secret_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("tencent_akid_secret", re.compile(r"\bAKID[A-Za-z0-9]{20,}\b")),
    ("github_pat_token", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("personal_email", re.compile(r"[A-Za-z0-9._%+-]+@(?:gmail|qq|163|icloud|outlook)\.com\b", re.IGNORECASE)),
]

EXPECTED_MODULES = (
    "3d-director",
    "3d-world-genesis",
    "3d-asset-forge",
    "3d-scene-assembly",
    "3d-physics-qa",
    "3d-target-cinema",
    "3d-target-webgame",
    "3d-target-engine",
)


def _iter_skill_files() -> list[Path]:
    files: list[Path] = []
    for root, dirs, filenames in os.walk(SKILL_ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for fname in filenames:
            p = Path(root) / fname
            if p.suffix.lower() in TEXT_SUFFIXES:
                files.append(p)
    return sorted(files)


class PublicHygieneTests(unittest.TestCase):
    def test_zero_secrets_personal_paths_or_forbidden_terms(self) -> None:
        extra_terms = [
            t.strip() for t in os.environ.get("WORLDFORGE_FORBIDDEN_TERMS", "").split(",") if t.strip()
        ]
        violations: list[str] = []

        for path in _iter_skill_files():
            rel = str(path.relative_to(SKILL_ROOT))
            if rel == "tests/test_public_hygiene.py":
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for rule_name, regex in SECRET_AND_PATH_PATTERNS:
                for m in regex.finditer(content):
                    violations.append(f"{rel}: matched {rule_name} ({m.group(0)!r})")
            for term in extra_terms:
                if term.lower() in content.lower():
                    violations.append(f"{rel}: contains forbidden local term {term!r}")

        self.assertEqual(violations, [], "Public hygiene violations detected:\n" + "\n".join(violations))

    def test_single_entry_skill_metadata_and_zero_nested_skill_md(self) -> None:
        skill_md = SKILL_ROOT / "SKILL.md"
        self.assertTrue(skill_md.is_file())
        text = skill_md.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        self.assertIn("name: yichen-worldforge-3d", text)
        self.assertLessEqual(len(text.split()), 2000)

        # Strictly zero nested SKILL.md files inside modules/
        all_skill_mds = list(SKILL_ROOT.rglob("SKILL.md"))
        self.assertEqual(all_skill_mds, [skill_md])

        # agents/openai.yaml present and references $yichen-worldforge-3d
        openai_yaml = SKILL_ROOT / "agents" / "openai.yaml"
        self.assertTrue(openai_yaml.is_file())
        self.assertIn("$yichen-worldforge-3d", openai_yaml.read_text(encoding="utf-8"))

        # All 8 module GUIDE.md files present and under 2,000 words
        for mod in EXPECTED_MODULES:
            guide = SKILL_ROOT / "modules" / mod / "GUIDE.md"
            self.assertTrue(guide.is_file(), f"Missing {guide}")
            self.assertLessEqual(len(guide.read_text(encoding="utf-8").split()), 2000)


if __name__ == "__main__":
    unittest.main()
