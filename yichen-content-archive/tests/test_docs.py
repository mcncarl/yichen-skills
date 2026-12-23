"""The documents promise only what the program does."""
import re
import unittest
from pathlib import Path

from content_archive import cli, companions, readers, save

SKILL = Path(__file__).resolve().parents[1]
GUIDES = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]


def text(path):
    return path.read_text(encoding="utf-8")


class DocumentTests(unittest.TestCase):
    def test_standalone_install_keeps_license_and_notices(self):
        collection = SKILL.parent
        if (collection / "scripts/validate_collection.py").is_file():
            self.assertEqual((SKILL / "LICENSE").read_bytes(), (collection / "LICENSE").read_bytes())
        terms = text(SKILL / "LICENSE")
        self.assertIn("non-commercial personal", terms)
        self.assertIn("business-operational purpose", terms)
        self.assertIn("prior written permission", " ".join(terms.split()))
        notices = text(SKILL / "THIRD_PARTY_NOTICES.md")
        self.assertIn("Copyright (c) 2026 Yichen (@mcncarl)", notices)
        self.assertIn("MIT License", notices)
        for path in (SKILL / "README.md", SKILL / "README.en.md", SKILL / "SKILL.md"):
            with self.subTest(file=path.name):
                self.assertIn("](LICENSE)", text(path))

    def test_the_header_fits_every_client(self):
        header = text(SKILL / "SKILL.md").split("---\n")[1]
        fields = dict(line.split(": ", 1) for line in header.strip().splitlines())
        self.assertEqual((set(fields), fields["name"]), ({"name", "description"}, SKILL.name))
        self.assertLessEqual(len(fields["description"]), 1024)
        self.assertNotRegex(fields["description"], r"[<>]|: ")

    def test_every_platform_is_described_everywhere(self):
        for path in (SKILL / "README.md", SKILL / "SKILL.md", SKILL / "references/platforms.md"):
            for reader in readers.READERS.values():
                with self.subTest(file=path.name, platform=reader.NAME):
                    self.assertIn(reader.NAME, text(path))
        for name in readers.OTHERS:
            self.assertIn(name, text(SKILL / "references/platforms.md"))

    def test_every_command_in_the_guides_is_accepted(self):
        commands = [line for path in (*GUIDES, SKILL / "README.md", SKILL / "README.en.md") for line in re.findall(r'^python3 \S*archive\.py"? (.+)$', text(path), re.M)]
        self.assertGreater(len(commands), 12)
        for line in commands:
            with self.subTest(command=line):
                words = [quoted or plain for quoted, plain in re.findall(r'"([^"]*)"|(\S+)', line)]
                cli.parser().parse_args(words)

    def test_every_option_is_explained_and_every_explained_option_exists(self):
        guide = text(SKILL / "references/library.md")
        actions = next(iter(cli.parser()._subparsers._group_actions)).choices["save"]._actions
        for option in {name for action in actions for name in action.option_strings if name.startswith("--")} - {"--help"}:
            self.assertIn(option, guide)
        known = {name for command in next(iter(cli.parser()._subparsers._group_actions)).choices.values() for action in command._actions for name in action.option_strings}
        for path in GUIDES:
            for option in set(re.findall(r"`(--[a-z-]+)", text(path))):
                with self.subTest(file=path.name, option=option):
                    self.assertIn(option, known)

    def test_every_status_and_reason_has_a_line(self):
        guide = text(SKILL / "references/library.md")
        source = "".join(text(path) for path in (SKILL / "scripts/content_archive").rglob("*.py"))
        raised = set(re.findall(r'SaveError\(\s*"([a-z_]+)"', source)) | set(re.findall(r'"((?:video|text|thread):[a-z_]+)"', source))
        self.assertGreater(len(raised), 30)
        for word in ("saved", "existing", "incomplete", "remaining", "unavailable", "failed", "unsupported", "repeated", "resting", "disk_low", "interrupted", "paid_run_interrupted",
                     "transcript:partial", "missing_dependency", "missing_credential", "transcription_failed", *save.REFUSALS, *save.FINAL, *save.OPEN, *raised - {"members_only"}):
            with self.subTest(word=word):
                self.assertIn(f"`{word}`", guide)

    def test_links_between_the_files_work(self):
        for path in (SKILL / "README.md", SKILL / "README.en.md", *GUIDES):
            for target in re.findall(r"\]\((?!https?://)([^)#]+)", text(path)):
                with self.subTest(file=path.name, target=target):
                    self.assertTrue((path.parent / target).exists())

    def test_bookmark_export_is_a_separate_skill(self):
        self.assertIn("yichen-skills --skill yichen-asr", companions.ASR_INSTALL)
        self.assertFalse((SKILL / "scripts/favorites.js").exists())
        for path in (SKILL / "README.md", SKILL / "README.en.md", SKILL / "SKILL.md"):
            self.assertIn("yichen-bookmarks-export", text(path))
            self.assertIn("--from", text(path))


if __name__ == "__main__":
    unittest.main()
