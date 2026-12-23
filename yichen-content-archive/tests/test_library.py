"""Finding stored works again, the lists for people and programs, and the command line around them."""
import errno
import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from content_archive import cli, files
from content_archive import library as library_module
from content_archive.files import SaveError, document, safe_name
from content_archive.library import Library, local_day

from .wire import DOUYIN, DOUYIN_MEDIA, X, ArchiveCase, douyin, online, x_answer, x_status


class SearchTests(ArchiveCase):
    def setUp(self):
        super().setUp()
        rows = {"1000000001": ("用 Claude 做网站，附完整步骤", 1766000000, "甲"), "1000000002": ("ＣＬＡＵＤＥ 写作技巧\n第二行讲标题", 1767000000, "乙"), "1000000003": ("今天的晚饭", 1768000000, "甲")}
        online(self, {f"/thread/{number}": x_answer(x_status(number, text=text, created_timestamp=when, media=None, author={"screen_name": "a", "name": name}))
                      for number, (text, when, name) in rows.items()})
        self.save("https://x.com/a/status/1000000001", "https://x.com/a/status/1000000002", "--collection", "X 书签")
        self.save("https://x.com/a/status/1000000003")

    def titles(self, *argv):
        return [row["title"][:6] for row in self.run_cli("search", *argv)["items"]]

    def test_every_word_counts_in_any_script_width_and_case(self):
        self.assertEqual(sorted(self.titles("claude")), ["用 Clau", "ＣＬＡＵＤＥ"])
        self.assertEqual(self.titles("claude", "标题"), ["ＣＬＡＵＤＥ"])
        self.assertEqual(self.titles("没有这个词"), [])
        self.assertEqual(self.titles("https://x.com"), [])  # links in the header are not content

    def test_filters_and_the_newest_first(self):
        self.assertEqual(self.titles(), ["今天的晚饭", "ＣＬＡＵＤＥ", "用 Clau"])
        self.assertEqual(self.titles("--collection", "X 书签"), ["ＣＬＡＵＤＥ", "用 Clau"])
        self.assertEqual(self.titles("甲"), ["今天的晚饭", "用 Clau"])
        self.assertEqual(self.titles("--since", "2025-12-29", "--until", "2025-12-30"), ["ＣＬＡＵＤＥ"])
        self.assertEqual((self.titles("--platform", "douyin"), self.titles("--limit", "1")), ([], ["今天的晚饭"]))
        self.assertEqual(self.run_cli("search", "--since", "昨天", code=2)["error"], "invalid_option")

    def test_words_are_found_as_a_reader_sees_them(self):
        row = self.run_cli("search", "步骤")["items"][0]
        path = self.library / row["path"] / "content.md"
        path.write_text("我的开头\n\n---\n\n参数 max\\_tokens 和 **重**点\\[1\\]", encoding="utf-8")  # rewritten by the user, no header any more
        path.with_name("transcript.txt").write_text("视频里说到供应链金融", encoding="utf-8")
        for word in ("max_tokens", "重点[1]", "我的开头", "供应链金融"):
            with self.subTest(word=word):
                self.assertEqual([hit["path"] for hit in self.run_cli("search", word)["items"]], [row["path"]])

    def test_a_hit_shows_where_the_word_stands_and_which_file_to_open(self):
        row = self.run_cli("search", "步骤")["items"][0]
        self.assertIn("附完整步骤", row["snippets"][0])
        self.assertTrue((self.library / row["path"] / "content.md").is_file())
        self.assertEqual(row["source"], "https://x.com/a/status/1000000001")


class LibraryTests(ArchiveCase):
    def test_someone_elses_folder_is_refused_and_an_empty_one_is_fine(self):
        self.library.mkdir()
        (self.library / "论文.docx").write_text("x", encoding="utf-8")
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.assertEqual(self.save(DOUYIN, code=2)["error"], "not_an_archive")
        self.assertEqual([path.name for path in self.library.iterdir()], ["论文.docx"])
        (self.library / "论文.docx").rename(self.library / ".DS_Store")
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "saved": 1})

    def test_the_lists_are_rebuilt_from_the_works_themselves(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN)["items"][0]
        for name in ("index.json", "index.md", "unavailable.json"):
            (self.library / name).unlink()
        (self.library / "items/douyin/broken").mkdir()
        (self.library / "items/douyin/broken/metadata.json").write_text("{half", encoding="utf-8")
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})
        self.assertIn(row["path"], (self.library / "index.md").read_text(encoding="utf-8"))

    def test_folders_the_user_arranged_are_still_found(self):
        wire = online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN)["items"][0]
        place = self.library / "items/我的分类 #1/做菜"
        place.mkdir(parents=True)
        (self.library / row["path"]).rename(place / "番茄 (1)")
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})
        self.assertEqual(sum("share/video" in url for url in wire.urls), 1)
        self.assertEqual(self.run_cli("search", "测试视频")["items"][0]["path"], "items/我的分类 #1/做菜/番茄 (1)")
        self.assertIn("(items/我的分类%20%231/做菜/番茄%20%281%29/content.md)", (self.library / "index.md").read_text(encoding="utf-8"))

    @unittest.skipIf(os.name == "nt", "links need a permission there")
    def test_a_linked_folder_on_another_disk_counts_and_a_circle_ends(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.save(DOUYIN)
        elsewhere = self.root / "disk"
        (self.library / "items/douyin").rename(elsewhere)
        (self.library / "items/douyin").symlink_to(elsewhere, target_is_directory=True)
        (elsewhere / "circle").symlink_to(self.library / "items", target_is_directory=True)
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})

    def test_folders_that_are_not_ours_or_got_lost_do_not_end_a_run(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN)["items"][0]
        for path in (self.library / "runs").iterdir():
            path.unlink()
        (self.library / "runs").rmdir()
        ours = self.library / row["path"]
        left = ours / ".speech-ab12_xyz"  # a killed run leaves the video it only wanted to hear, and halves of others
        theirs = self.library / "items/别的工具"
        for folder in (left, ours / ".speech-notes", theirs / ".speech-ab12_xyz"):
            folder.mkdir(parents=True)
            (folder / "video.mp4").write_bytes(b"x")
        for path in (ours / "video-2.mp4.part", ours / "我的.part", theirs / "video.mp4.part"):
            path.write_bytes(b"x")
        (theirs / "metadata.json").write_text('{"platform": "douyin", "id": "1", "schema": "another/1"}', encoding="utf-8")
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})
        self.assertEqual((left.exists(), (ours / "video-2.mp4.part").exists(), len(list((self.library / "runs").iterdir()))), (False, False, 1))
        # Whatever this program did not make stays, here and in the folder of another tool.
        for path in (ours / ".speech-notes/video.mp4", ours / "我的.part", theirs / ".speech-ab12_xyz/video.mp4", theirs / "video.mp4.part"):
            self.assertTrue(path.exists(), path)

    def test_one_damaged_file_does_not_stop_the_others(self):
        wire = online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA, "fxtwitter": x_answer(x_status(media=None))})
        row, other = self.save(DOUYIN, X)["items"]
        path = self.library / row["path"] / "metadata.json"
        for name in json.loads(path.read_text(encoding="utf-8")):
            for odd in (None, 5, "x", [None, 5], {"a": []}):
                facts = json.loads(path.read_text(encoding="utf-8"))
                path.write_text(json.dumps({**facts, name: odd}), encoding="utf-8")
                self.assertEqual(self.run_cli("search", "第一行")["items"][0]["path"], other["path"])
                self.assertTrue(self.run_cli("status")["exists"])
                self.assertIn(self.save(X, DOUYIN, "--preview")["counts"].get("existing"), (1, 2))
                path.write_text(json.dumps(facts), encoding="utf-8")
        for name in ("unavailable.json", "index.json"):
            (self.library / name).write_text("[1]", encoding="utf-8")
        wire.seen.clear()
        self.assertEqual((self.save(DOUYIN, X)["counts"], wire.seen), ({"links": 2, "existing": 2}, []))

    def test_a_first_run_that_ends_at_once_leaves_a_usable_archive(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        with patch.object(library_module, "replace_text", side_effect=KeyboardInterrupt):
            self.save(DOUYIN, code=130)
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "saved": 1})

    def test_hostile_titles_stay_inside_their_cell_folder_and_header(self):
        evil = "../../etc | [x](javascript:alert(1)) <script>alert(1)</script> `id` $HOME\n---\nsource: evil"
        online(self, {"fxtwitter": x_answer(x_status(text=evil, author={"screen_name": "a", "name": "|<img src=x>\n# h"}, media=None))})
        row = self.save(X)["items"][0]
        day = local_day("2025-12-17T19:33:20Z")  # the 17th or the 18th, depending on where the test runs
        self.assertRegex(row["path"], rf"^items/x/{day}-[^/\\\\$`|<>&;()\[\]]+$")
        index = (self.library / "index.md").read_text(encoding="utf-8")
        table = [line for line in index.splitlines() if day in line]
        self.assertEqual((len(table), table[0].count("|")), (1, 5))
        self.assertNotIn("<script", index + self.item(row)[0])
        self.assertNotIn("<img", index)
        self.assertIn("<script>", self.item(row)[1]["title"])  # the data keeps what was written
        header = self.item(row)[0].split("\n---\n")[0]
        self.assertEqual([line.split(":")[0] for line in header.splitlines()[1:]], ["title", "platform", "author", "published_at", "source", "saved_at"])

    def test_a_file_is_replaced_whole_or_not_at_all(self):
        path = self.root / "a.md"
        path.write_text("alt", encoding="utf-8")
        with patch.object(files.os, "replace", side_effect=OSError(errno.ENOSPC, "full")), self.assertRaises(OSError):
            files.replace_text(path, "neu")
        self.assertEqual(path.read_text(encoding="utf-8"), "alt")

    def test_names_fit_every_file_system(self):
        self.assertEqual([safe_name(text) for text in ("a/b\\c:d", "  ..hidden  ", "\u202eevil\u200b", "CON?*<>|", "", None, "🎉" * 80)],
                         ["a_b_c_d", "hidden", "evil", "CON", "item", "item", "🎉" * 27])
        self.assertLessEqual(len(safe_name("字" * 200).encode()), 120)
        self.assertEqual(document([("title", 'a"\nb: c'), ("empty", None)], None, "x"), '---\ntitle: "a\\"\\nb: c"\n---\n\nx\n')

    def test_days_follow_this_computer(self):
        self.assertEqual((local_day("2026-12-23"), local_day(None), local_day("soon")), ("2026-12-23", None, None))
        self.assertRegex(local_day("2026-12-23T12:00:00Z"), r"^2026-12-2[34]$")


class CommandTests(ArchiveCase):
    def test_a_preview_asks_nobody_and_writes_nothing(self):
        wire = online(self, {})
        out = self.save(DOUYIN, X, "https://youtu.be/dQw4w9WgXcQ", DOUYIN, "--preview", "--transcribe", "stepfun")
        self.assertEqual(out["counts"], {"links": 4, "to_do": 2, "unsupported": 1, "repeated": 1})
        self.assertEqual(out["platforms"]["x"]["asks"], ["api.fxtwitter.com", "pbs.twimg.com", "video.twimg.com"])
        self.assertIn("StepFun", out["speech"])
        self.assertEqual((wire.seen, self.library.exists()), ([], False))

    def test_a_preview_names_notes_that_cannot_be_opened(self):
        out = self.save("https://www.xiaohongshu.com/explore/64b8f0a1000000001203e0ab", "--preview")
        self.assertEqual((out["counts"], out["unsupported"][0]["reason"]), ({"links": 1, "unsupported": 1}, "share_link_needed"))

    def test_a_preview_knows_what_is_stored(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.save(DOUYIN)
        self.assertEqual(self.save(DOUYIN, X, "--preview")["counts"], {"links": 2, "existing": 1, "to_do": 1})
        self.assertEqual(self.save(DOUYIN, "--preview", "--transcribe", "whisper")["counts"], {"links": 1, "speech_only": 1})

    def test_mistakes_are_explained_before_anything_happens(self):
        empty, binary = self.root / "empty.txt", self.root / "binary.txt"
        empty.write_text("# nothing\n没有链接\n", encoding="utf-8")
        binary.write_bytes(b"\xff\xfe\x00")
        for argv, code in ((("save",), "no_links"), (("save", "--from", str(self.root / "gone.txt")), "no_link_file"), (("save", "--from", str(empty)), "no_links"),
                           (("save", "--from", str(binary)), "no_link_file"), (("save", "douyin.com/video/1"), "invalid_url"), (("save", DOUYIN, "--limit", "0"), "invalid_option"),
                           (("save", DOUYIN, "--minutes", "nan"), "invalid_option"), (("search", "x"), "no_archive")):
            with self.subTest(argv=argv):
                self.assertEqual(self.run_cli(*argv, code=2)["error"], code)
        self.assertFalse(self.library.exists())

    def test_a_file_that_cannot_be_written_is_explained(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        for error, words in ((PermissionError(errno.EACCES, "in use"), "没有权限"), (OSError(errno.ENOSPC, "full"), "磁盘满了"), (OSError(errno.EIO, "odd"), "odd")):
            with patch.object(Library, "publish", side_effect=error):
                out = self.save(DOUYIN, code=2)
            self.assertEqual(out["error"], "write_failed")
            self.assertIn(words, out["message"])
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})

    def test_links_in_comments_are_counted(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        links = self.root / "links.txt"
        links.write_text(f"# {X}\n#待看 {DOUYIN}\n", encoding="utf-8")
        out = self.save("--from", str(links))
        self.assertEqual((out["counts"], out["links_in_comments"]), ({"links": 1, "saved": 1}, 1))

    def test_links_from_standard_input(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        with patch("sys.stdin", io.TextIOWrapper(io.BytesIO(("\ufeff" + DOUYIN).encode()))):
            self.assertEqual(self.save("--from", "-")["counts"], {"links": 1, "saved": 1})

    def test_status_before_and_after(self):
        out = self.run_cli("status")
        self.assertEqual((out["exists"], out["companions"]["yichen-asr"]), (False, "npx skills add mcncarl/yichen-skills --skill yichen-asr"))
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA, "fxtwitter": x_answer(x_status()), "pbs.twimg.com": ConnectionResetError()})
        self.save(DOUYIN, X, "--collection", "收藏")
        out = self.run_cli("status")
        self.assertEqual((out["works"], out["platforms"], out["with_video"], out["collections"]), (2, {"douyin": 1, "x": 1}, 1, {"收藏": 2}))
        self.assertEqual([row["missing"] for row in out["incomplete"]], [["images:1:network_error"]])

    def test_the_default_place_and_its_override(self):
        seen = []
        with patch.object(cli, "Library", side_effect=lambda root, create=False: seen.append(Path(root)) or (_ for _ in ()).throw(SaveError("no_archive", "", library=""))):
            for value in ("", str(self.root / "elsewhere")):
                with patch.dict(os.environ, {"YICHEN_ARCHIVE_HOME": value}), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    cli.main(["status"])
        self.assertEqual(seen, [Path.home() / "Documents/content-archive", self.root / "elsewhere"])


if __name__ == "__main__":
    unittest.main()
