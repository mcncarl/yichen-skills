"""Only public links cross the boundary from the bookmarks companion."""

import json
from unittest.mock import patch

from .wire import ArchiveCase


class HandoffTests(ArchiveCase):
    def test_only_asr_can_be_invoked_as_a_companion(self):
        with patch("shutil.which", side_effect=AssertionError("unexpected external tool lookup")):
            self.assertEqual(set(self.run_cli("status")["companions"]), {"yichen-asr"})

    def test_preview_reads_an_explicit_export_without_touching_an_account(self):
        links = self.root / "export.txt"
        links.write_text(
            "https://www.xiaohongshu.com/user/profile/" + "a" * 24 + "/" + "b" * 24 + "?xsec_token=example_only\n"
            "https://www.douyin.com/video/7611845735025364265\n"
            "https://x.com/a/status/1234567890\n",
            encoding="utf-8",
        )
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected child process")):
            out = self.save("--from", str(links), "--preview")
        self.assertEqual(set(out["platforms"]), {"xiaohongshu", "douyin", "x"})
        self.assertEqual(out["counts"], {"links": 3, "to_do": 3})
        self.assertNotIn("example_only", json.dumps(out))
        self.assertFalse(self.library.exists())

    def test_other_sites_and_podcasts_have_no_download_route(self):
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected child process")):
            out = self.save("https://example.org/", "https://example.org/other.mp4",
                            "https://www.xiaoyuzhoufm.com/episode/123456789012345678901234", "--preview")
        self.assertEqual(out["counts"], {"links": 3, "unsupported": 3})
        self.assertEqual(out["platforms"], {})
        self.assertFalse(self.library.exists())
