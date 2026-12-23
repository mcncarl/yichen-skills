"""Whole runs: first save, repeated runs, gaps, refusals, interruptions. Contents are invented, nothing goes online."""
import json
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from content_archive import files, save
from content_archive.library import Library

from .test_article import SHORT_ID, article_html
from .wire import (DOUYIN, DOUYIN_MEDIA, MP4, PNG, X, ArchiveCase, clip, data, douyin, moved, online, page, picture, router, x_answer, x_status)

GONE = router({"item_list": [], "filter_list": [{"aweme_id": "7000000000000000001"}]})
NOTE = "64b8f0a1000000001203e0ab"


def works(count):
    return [f"https://www.douyin.com/video/70000000000000000{n:02d}" for n in range(1, count + 1)]


def any_douyin(count):
    return {**{f"share/video/70000000000000000{n:02d}/": douyin(f"70000000000000000{n:02d}") for n in range(1, count + 1)}, **DOUYIN_MEDIA}


class FirstRunTests(ArchiveCase):
    def test_text_pictures_and_video_land_in_one_folder_per_work(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA, "fxtwitter": x_answer(x_status()), "pbs.twimg.com": picture()})
        out = self.save(DOUYIN, X)
        self.assertEqual(out["counts"], {"links": 2, "saved": 2})
        text, facts = self.item(out["items"][0])
        self.assertEqual(self.files(out["items"][0]), ["content.md", "cover.png", "metadata.json", "video.mp4"])
        self.assertEqual((self.library / out["items"][0]["path"] / "video.mp4").read_bytes(), MP4)
        self.assertIn('title: "一条测试视频"', text)
        self.assertIn("[![封面](cover.png)](video.mp4)", text)
        self.assertEqual((facts["keys"], facts["missing"]), (["douyin:7000000000000000001"], []))
        text, _ = self.item(out["items"][1])
        self.assertIn("![](images/001.png)", text)
        index = (self.library / "index.md").read_text(encoding="utf-8")
        self.assertIn("## 抖音（1）", index)
        self.assertIn(f"[一条测试视频]({out['items'][0]['path']}/content.md) | 视频 |", index)
        self.assertEqual([row["platform"] for row in json.loads((self.library / "index.json").read_text(encoding="utf-8"))["items"]], ["x", "douyin"])

    def test_a_kind_that_cannot_be_read_is_named_in_the_lists_and_not_asked_for_again(self):
        article = router({"item_list": [], "filter_list": [{"aweme_id": "7000000000000000001", "filter_reason": "long_article_low_version"}]})
        wire = online(self, {"iesdouyin.com": article})
        link = DOUYIN.replace("video", "article")
        for _ in range(2):
            self.assertEqual(self.save(link, code=1)["counts"], {"links": 1, "unavailable": 1})
        self.assertEqual(len(wire.seen), 1)
        self.assertRegex((self.library / "index.md").read_text(encoding="utf-8"), r"打不开的链接[^#]*抖音 \| https://www\.douyin\.com/article/7000000000000000001 \| 这是抖音的“文章”")

    def test_no_signature_or_sharer_reaches_the_disk_or_the_report(self):
        online(self, {"v.douyin.com": moved("https://www.iesdouyin.com/share/video/7000000000000000001/?sec_uid=SECRET"), "iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        out = self.save("https://v.douyin.com/iABC/?token=SECRET", "https://www.douyin.com/user/SECRET?token=SECRET")
        self.assertEqual(out["counts"], {"links": 2, "saved": 1, "unsupported": 1})
        self.assertNotIn("token", json.dumps(out) + self.progress.getvalue())
        for path in self.library.rglob("*"):
            if path.is_file() and path.suffix in {".md", ".json"}:
                self.assertNotRegex(path.read_text(encoding="utf-8"), "token|sign=|sec_uid", path.name)

    def test_light_saves_say_what_they_left_out(self):
        wire = online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN, "--media", "none")["items"][0]
        text, facts = self.item(row)
        self.assertEqual((len(wire.seen), row["status"], self.files(row)), (1, "saved", ["content.md", "metadata.json"]))
        self.assertIn("（视频没有存在本地，见来源链接。）", text)
        self.assertEqual(facts["videos"][0]["missing"], "not_requested")
        # Asking for more later fetches exactly that.
        self.assertEqual(self.save(DOUYIN, "--media", "images")["counts"], {"links": 1, "existing": 1})
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "saved": 1})
        self.assertIn("(video.mp4)", self.item(row)[0])

    def test_an_article_keeps_its_picture_places_and_says_what_it_cannot_store(self):
        body = ('<p>这是一段足够长的正文内容，用来通过最短正文门槛的检查，避免被当作摘要。</p><p><img data-src="https://mmbiz.qpic.cn/a/640?wx_fmt=png&amp;tp=x"></p>'
                '<p>图后面的字</p><iframe class="video_iframe" data-mpvid="wxv_123"></iframe>')
        online(self, {"mp.weixin.qq.com": page(article_html(body=body)), "mmbiz.qpic.cn": picture()})
        row = self.save(f"https://mp.weixin.qq.com/s/{SHORT_ID}")["items"][0]
        text, facts = self.item(row)
        self.assertEqual((row["status"], row["limits"], facts["author"]), ("saved", ["video:embedded"], "测试公众号"))
        self.assertLess(text.index("](images/001.png)"), text.index("图后面的字"))
        self.assertIn('not_saved: ["video:embedded"]', text)


class RepeatedRunTests(ArchiveCase):
    def test_a_stored_work_is_never_requested_again(self):
        wire = online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.save(DOUYIN)
        before = len(wire.seen)
        out = self.save(DOUYIN, DOUYIN + "?again=1", DOUYIN.replace("video", "note"))
        self.assertEqual((out["counts"], len(wire.seen)), ({"links": 3, "existing": 1, "repeated": 2}, before))
        self.assertNotIn("items", out)

    def test_a_long_list_continues_where_the_last_run_ended(self):
        wire = online(self, any_douyin(5))
        first = self.save(*works(5), "--limit", "2")
        self.assertEqual(first["counts"], {"links": 5, "saved": 2, "remaining": 3})
        self.assertEqual(first["again"], "now")
        self.assertIn("还有 3 条没轮到", first["next"][0])
        self.assertEqual(self.save(*works(5), "--limit", "2")["counts"], {"links": 5, "existing": 2, "saved": 2, "remaining": 1})
        last = self.save(*works(5), "--limit", "2")
        self.assertEqual((last["counts"], "again" in last), ({"links": 5, "existing": 4, "saved": 1}, False))
        self.assertEqual(sum("/share/video/" in url for url in wire.urls), 5)
        self.assertEqual(len(list((self.library / "runs").iterdir())), 3)

    def test_the_time_limit_starts_nothing_new_and_cuts_off_what_runs_far_beyond_it(self):
        clock = [1000.0]

        def later(seconds, answer):
            def play():
                clock[0] += seconds
                return answer()
            return play
        wire = online(self, {**any_douyin(3), "share/video/7000000000000000001/": later(70, douyin)})
        with patch.object(save.time, "monotonic", side_effect=lambda: clock[0]):
            self.assertEqual(self.save(*works(3), "--minutes", "1")["counts"], {"links": 3, "saved": 1, "remaining": 2})
            wire.answers["douyinvod.com"] = [later(150, clip)]
            out = self.save(works(3)[1], "--minutes", "1")
            self.assertEqual(out["items"][0]["missing"], ["videos:1:out_of_time"])
            self.assertIn("--minutes 60", " ".join(out["next"]))
            self.assertEqual(self.save(works(3)[1], "--minutes", "9")["counts"], {"links": 1, "saved": 1})

    def test_only_the_missing_picture_is_fetched_again(self):
        answers = {"iesdouyin.com": douyin(images=[{"url_list": [f"https://p3.douyinpic.com/{n}.png"]} for n in (1, 2)]), "/1.png": picture(), "/2.png": ConnectionResetError()}
        wire = online(self, answers)
        row = self.save(DOUYIN)["items"][0]
        self.assertEqual((row["status"], row["missing"]), ("incomplete", ["images:1:network_error"]))
        self.assertIn("](https://p3.douyinpic.com/2.png)", self.item(row)[0])  # the reader still finds the picture
        wire.answers["/2.png"] = [picture()]
        wire.seen.clear()
        self.assertEqual(self.save(DOUYIN)["items"][0]["status"], "saved")
        self.assertEqual([url[-6:] for url in wire.urls], ["00001/", "/2.png"])
        text, facts = self.item(row)
        self.assertIn("](images/002.png)", text)
        self.assertEqual((facts["missing"], "tries" in facts, "not_saved" in text), ([], False, False))

    def test_a_gap_that_the_next_run_can_fill_is_announced(self):
        wire = online(self, {"iesdouyin.com": douyin(images=[{"url_list": ["https://p3.douyinpic.com/1.png"]}]), "/1.png": TimeoutError()})
        out = self.save(DOUYIN)
        self.assertEqual((out["items"][0]["missing"], out["again"]), (["images:1:timeout"], "now"))
        wire.answers["/1.png"] = [picture]
        self.assertNotIn("again", self.save(DOUYIN))

    def test_a_gap_that_never_closes_is_given_up_until_asked(self):
        wire = online(self, {"iesdouyin.com": douyin(images=[{"url_list": ["https://p3.douyinpic.com/1.png"]}]), "/1.png": page("", status=503)})
        runs = []
        for _ in range(5):
            wire.seen.clear()
            self.save(DOUYIN)
            runs.append(bool(wire.seen))
        self.assertEqual(runs, [True, True, True, False, False])
        self.save(DOUYIN, "--retry")
        self.assertTrue(wire.seen)

    def test_a_video_is_known_again_when_its_best_version_has_another_name(self):
        def post(size, *names):
            videos = [{"url": "", "formats": [{"container": "mp4", "bitrate": 2176000, "url": f"https://video.twimg.com/amplify_video/{n}111111111111111111/vid/avc1/{size}/{name}.mp4"}]}
                      for n, name in enumerate(names, 1)]
            return x_answer(x_status(media={"photos": [{"url": "https://pbs.twimg.com/media/a.jpg"}], "videos": videos}))
        online(self, {"fxtwitter": post("1280x720", "NameOfTheFirstFile", "NameOfTheSecondOne"), "video.twimg.com": clip(), "pbs.twimg.com": ConnectionResetError(54, "reset")})
        row = self.save(X)["items"][0]
        self.assertEqual(row["missing"], ["images:1:network_error"])
        wire = online(self, {"fxtwitter": post("1268x720", "AnotherLongFileName", "YetAnotherFileName"), "pbs.twimg.com": picture()})
        row = self.save(X)["items"][0]
        self.assertEqual((row["status"], [url for url in wire.urls if "video.twimg" in url]), ("saved", []))
        self.assertEqual([name for name in self.files(row) if name.endswith(".mp4")], ["video-1.mp4", "video-2.mp4"])

    def test_one_video_is_stored_once_however_often_the_post_shows_it(self):
        def formats(size, name):
            return [{"url": "", "formats": [{"container": "mp4", "bitrate": 2176000, "url": f"https://video.twimg.com/amplify_video/1111111111111111111/vid/avc1/{size}/{name}.mp4"}]}]
        status = x_status(media={"photos": [{"url": "https://pbs.twimg.com/media/a.jpg"}], "videos": formats("1280x720", "FirstFileName")},
                          quote={"id": "42", "text": "原帖", "author": {"screen_name": "q"}, "media": {"videos": formats("640x360", "SecondFileName")}})
        online(self, {"fxtwitter": x_answer(status), "video.twimg.com": clip(), "pbs.twimg.com": ConnectionResetError(54, "reset")})
        row = self.save(X)["items"][0]
        self.assertEqual([name for name in self.files(row) if name.endswith(".mp4")], ["video.mp4"])
        # An earlier version kept two copies. Reading the post again must not add a third.
        folder = self.library / row["path"]
        facts = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
        (folder / "video-2.mp4").write_bytes(MP4)
        facts["videos"].append({"index": 2, "source": "https://video.twimg.com/amplify_video/1111111111111111111/vid/avc1/1920x1080/OldName.mp4", "path": "video-2.mp4"})
        (folder / "metadata.json").write_text(json.dumps(facts), encoding="utf-8")
        for _ in range(3):
            self.save(X, "--retry")
            with self.minutes_later(60 * 25):
                self.save(X, "--retry")
        self.assertEqual([name for name in self.files(row) if name.endswith(".mp4")], ["video-2.mp4", "video.mp4"])

    def test_a_clear_refusal_leads_to_the_smaller_video_at_once(self):
        play = "https://aweme.snssdk.com/play?video_id=v&ratio=720p&line=0"
        item = {"duration": 9000, "play_addr": {"url_list": [play]}, "cover": {"url_list": []}}
        for refusal in (page("", status=404), page("<html>")):
            with self.subTest(status=refusal.status):
                self.library = self.root / f"kept-{refusal.status}"
                online(self, {"iesdouyin.com": lambda: douyin(video=item), "ratio=720p": refusal, "ratio=540p": clip()})
                self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "saved": 1})

    def test_a_hiccup_is_no_reason_for_a_worse_video_until_it_happens_again(self):
        play = "https://aweme.snssdk.com/play?video_id=v&ratio=720p&line=0"
        item = {"duration": 9000, "play_addr": {"url_list": [play]}, "cover": {"url_list": []}}
        answers = {"iesdouyin.com": lambda: douyin(video=item), "ratio=720p": ConnectionResetError(54, "reset"), "ratio=540p": clip()}
        online(self, answers)
        self.assertEqual(self.save(DOUYIN)["items"][0]["missing"], ["videos:1:network_error"])
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "saved": 1})

    def test_a_too_large_video_waits_for_a_higher_limit(self):
        huge = lambda: clip(Content_Length=str(700 * 1024 ** 2))
        wire = online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA, "douyinvod.com": huge})
        out = self.save(DOUYIN)
        self.assertEqual(out["items"][0]["missing"], ["videos:1:video_too_large"])
        self.assertIn("--max-video", " ".join(out["next"]))
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})
        wire.answers["douyinvod.com"] = [clip()]
        self.assertEqual(self.save(DOUYIN, "--max-video", "900")["counts"], {"links": 1, "saved": 1})

    def test_the_users_own_words_are_never_overwritten(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN, "--media", "none")["items"][0]
        path = self.library / row["path"] / "content.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n我的笔记\n", encoding="utf-8")
        mine = path.read_bytes()
        for _ in range(2):
            row = self.save(DOUYIN)["items"][0] if _ == 0 else row
            self.assertEqual(path.read_bytes(), mine)
        self.assertTrue(row["content_kept"])
        self.assertIn("video.mp4", self.files(row))
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})

    def test_a_text_the_user_deleted_comes_back(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN)["items"][0]
        (self.library / row["path"] / "content.md").unlink()
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "saved": 1})
        self.assertIn("一条测试视频", self.item(row)[0])
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})


class ChangedOriginalTests(ArchiveCase):
    def test_the_text_as_it_was_saved_stays_when_the_author_rewrites_it(self):
        wire = online(self, {"iesdouyin.com": douyin(desc="原来的长文案，有很多内容"), **DOUYIN_MEDIA})
        row = self.save(DOUYIN, "--media", "images")["items"][0]
        wire.answers["iesdouyin.com"] = [douyin(desc="改短了")]
        out = self.save(DOUYIN)
        name = out["items"][0]["earlier_text"]
        self.assertRegex(name, r"^content-\d{4}-\d\d-\d\d\.md$")
        self.assertIn("原来的长文案", (self.library / row["path"] / name).read_text(encoding="utf-8"))
        self.assertIn("改短了", self.item(row)[0])
        self.assertIn("你当初存的那一版", " ".join(out["next"]))

    def test_a_picture_is_known_by_its_file_and_not_by_its_place(self):
        def post(*names):
            return douyin(images=[{"url_list": [f"https://p{n}.douyinpic.com/tos/{name}~tplv.webp?sign=SECRET"]} for n, name in enumerate(names)])
        pixel = {name: PNG + name.encode() * 9 for name in ("first-picture", "second-picture", "third-picture")}
        wire = online(self, {"iesdouyin.com": post(*pixel), **{name: lambda body=body: picture(body) for name, body in pixel.items()}, "second-picture": ConnectionResetError()})
        row = self.save(DOUYIN)["items"][0]
        wire.answers.update({"iesdouyin.com": [post("second-picture", "third-picture")], "second-picture": [lambda: picture(pixel["second-picture"])]})
        self.assertEqual(self.save(DOUYIN)["items"][0]["status"], "saved")
        folder, (text, facts) = self.library / row["path"], self.item(row)
        self.assertEqual([((folder / item["path"]).read_bytes(), item.get("gone", False)) for item in facts["images"]],
                         [(pixel["second-picture"], False), (pixel["third-picture"], False), (pixel["first-picture"], True)])
        places = [text.index(f"]({item['path']})") for item in facts["images"]]  # the one the author removed is still shown, after the others
        self.assertEqual(places, sorted(places))
        self.assertLess(places[1], text.index("现在原帖里没有的图"))
        self.assertLess(text.index("现在原帖里没有的图"), places[2])

    def test_addresses_that_look_alike_never_make_three_pictures_one(self):
        def post(names):
            return douyin(images=[{"url_list": [f"https://p3.douyinpic.com/{name}/a-very-long-part-that-is-the-same.webp"]} for name in names])
        wire = online(self, {"iesdouyin.com": post("ab"), "/a/": lambda: picture(PNG + b"a"), "/b/": ConnectionResetError()})
        row = self.save(DOUYIN)["items"][0]
        wire.answers["/b/"] = [lambda: picture(PNG + b"b")]
        self.save(DOUYIN)
        folder, facts = self.library / row["path"], self.item(row)[1]
        self.assertEqual([(folder / item["path"]).read_bytes()[-1:] for item in facts["images"] if not item.get("gone")], [b"a", b"b"])

    def test_a_crash_between_metadata_and_text_does_not_freeze_the_text(self):
        wire = online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA, "douyinvod.com": page("", status=503)})
        row = self.save(DOUYIN)["items"][0]
        wire.answers["douyinvod.com"] = [clip]
        real, seen = save.replace_text, []

        def crash(path, text):
            if path.name == "content.md" and "](video.mp4)" in text:
                seen.append(path)
                raise KeyboardInterrupt
            return real(path, text)
        with patch.object(save, "replace_text", side_effect=crash):
            self.save(DOUYIN, code=130)
        self.assertTrue(seen)
        self.assertNotIn("](video.mp4)", self.item(row)[0])
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "saved": 1})  # the next run notices the older text by itself
        self.assertIn("](video.mp4)", self.item(row)[0])
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})

    def test_a_run_may_end_before_any_of_its_writes(self):
        """Whatever write the run dies in, the next run ends with a complete work and an up-to-date text."""
        steps = 0
        for step in range(40):
            self.library, count = self.root / f"kept-{step}", [0]
            online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
            real = files.os.replace

            def dies(*paths):
                count[0] += 1
                if count[0] == step + 1:
                    raise KeyboardInterrupt
                return real(*paths)
            with patch.object(files.os, "replace", side_effect=dies):
                died = "error" in self.run_cli_any("save", DOUYIN)
            if not died:
                break
            steps += 1
            self.save(DOUYIN)
            row = Library(self.library).rows()[0]
            text, facts = self.item(row)
            self.assertEqual((facts["missing"], "](video.mp4)" in text, "没有存在本地" in text), ([], True, False), step)
            self.assertEqual(self.files({"path": row["path"]}), ["content.md", "cover.png", "metadata.json", "video.mp4"], step)  # nothing twice, nothing left over
            self.assertEqual(facts["content_sha256"][0], files.digest(self.library / row["path"] / "content.md"), step)  # still known as our own text
            self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})
        self.assertGreater(steps, 8)

    def test_a_text_that_came_only_in_part_is_asked_for_again(self):
        visitor = {"genvisitor2": page(""), "visitor/visitor": page("")}
        row = {"idstr": "5000000000000001", "mblogid": "PabcdEfgh", "text_raw": "只有开头", "isLongText": True, "user": {"screen_name": "某人"}}
        wire = online(self, {**visitor, "statuses/show": data(row), "longtext": page("", status=403)})
        link = "https://m.weibo.cn/detail/5000000000000001"
        out = self.save(link)
        self.assertEqual((out["items"][0]["status"], out["items"][0]["missing"]), ("incomplete", ["text:only_the_beginning"]))
        wire.answers["longtext"] = [data({"data": {"longTextContent": "只有开头，现在有了全文"}})]
        self.assertEqual(self.save(link)["items"][0]["status"], "saved")
        self.assertIn("现在有了全文", self.item(out["items"][0])[0])


    def test_the_earlier_text_is_still_found(self):
        wire = online(self, {"iesdouyin.com": douyin(desc="铸铁锅的完整做法"), **DOUYIN_MEDIA})
        row = self.save(DOUYIN, "--media", "none")["items"][0]
        wire.answers["iesdouyin.com"] = [douyin(desc="看主页")]
        self.save(DOUYIN)
        self.assertEqual([hit["path"] for hit in self.run_cli("search", "铸铁锅")["items"]], [row["path"]])

    def test_what_changes_by_itself_is_no_new_version(self):
        def vote(total, share):
            return x_answer(x_status(poll={"choices": [{"label": "甲", "percentage": share}, {"label": "乙", "percentage": 100 - share}], "total_votes": total}))
        wire = online(self, {"fxtwitter": vote(10, 60), "pbs.twimg.com": picture()})
        self.save(X, "--media", "none")
        wire.answers["fxtwitter"] = [vote(99, 71)]
        self.assertNotIn("earlier_text", self.save(X)["items"][0])
        self.assertIn("71%", self.item(self.save(X, "--preview") and Library(self.library).rows()[0])[0])


class ThreadTests(ArchiveCase):
    posts = [x_status(str(1000000001 + n), text=text, media=None) for n, text in enumerate(("主帖", "第二条：全部步骤", "第三条：结论"))]
    branch = x_status("1000000050", text="另一条回复", media=None)
    link = "https://x.com/someone/status/{}".format

    def test_another_answer_below_the_same_post_is_its_own_work(self):
        for order in ((1000000001, 1000000050), (1000000050, 1000000001)):
            with self.subTest(order=order):
                self.library = self.root / f"kept-{order[0]}"
                online(self, {"/thread/1000000001": x_answer(*self.posts), "/thread/1000000050": x_answer(self.posts[0], self.branch, wanted="1000000050")})
                rows = [self.save(self.link(number))["items"][0] for number in order]
                texts = {number: self.item(row)[0] for number, row in zip(order, rows)}
                self.assertIn("第三条：结论", texts[1000000001])
                self.assertIn("另一条回复", texts[1000000050])
                self.assertEqual(self.save(self.link(1000000002))["counts"], {"links": 1, "existing": 1})
                self.assertEqual(len(Library(self.library).rows()), 2)

    def test_the_same_thread_from_two_links_is_one_work_and_may_grow(self):
        wire = online(self, {"/thread/1000000002": x_answer(*self.posts[:2], wanted="1000000002"), "/thread/1000000001": x_answer(*self.posts)})
        row = self.save(self.link(1000000002))["items"][0]
        self.assertNotIn("第三条", self.item(row)[0])
        again = self.save(self.link(1000000001))["items"][0]
        self.assertEqual((again["path"], "第三条：结论" in self.item(row)[0], "earlier_text" in again), (row["path"], True, False))  # longer, not rewritten
        self.assertEqual(self.save(*map(self.link, (1000000001, 1000000002, 1000000003)))["counts"], {"links": 3, "existing": 3})
        self.assertEqual(len(wire.seen), 2)


class IdentityTests(ArchiveCase):
    def test_two_names_of_one_work_make_one_folder(self):
        wire = online(self, {"v.douyin.com": moved("https://www.iesdouyin.com/share/video/7000000000000000001/"), "iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.save(DOUYIN)
        wire.seen.clear()
        short = "https://v.douyin.com/iABC/"
        self.assertEqual((self.save(short)["counts"], len(wire.seen)), ({"links": 1, "existing": 1}, 1))
        self.assertEqual((self.save(short)["counts"], len(wire.seen)), ({"links": 1, "existing": 1}, 1))  # the short link is known now
        self.assertEqual(len(list((self.library / "items/douyin").iterdir())), 1)

    def test_any_post_of_a_stored_thread_is_already_there(self):
        rows = [x_status("1000000001", media=None), x_status("1000000002", media=None)]
        wire = online(self, {"fxtwitter": x_answer(*rows, wanted="1000000001")})
        self.save("https://x.com/someone/status/1000000001")
        self.assertEqual(self.save("https://x.com/someone/status/1000000002")["counts"], {"links": 1, "existing": 1})
        self.assertEqual(len(wire.seen), 1)

    def test_a_short_and_a_long_article_link_are_one_article(self):
        online(self, {"mp.weixin.qq.com": page(article_html()), "mmbiz.qpic.cn": picture()})
        self.save(f"https://mp.weixin.qq.com/s/{SHORT_ID}")
        out = self.save("https://mp.weixin.qq.com/s?__biz=MzA3MDM3NjE5NQ==&mid=2650000001&idx=1&sn=0123456789abcdef0123456789abcdef")
        self.assertEqual(out["counts"], {"links": 1, "existing": 1})

    def test_collections_come_from_the_list_and_add_up(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        links = self.root / "links.txt"
        links.write_text(f"# collection: 抖音收藏\n{DOUYIN}\n", encoding="utf-8")
        self.assertEqual(self.save("--from", str(links))["collection"], "抖音收藏")
        self.save(DOUYIN, "--collection", "灵感")
        self.assertEqual(Library(self.library).rows()[0]["collections"], ["抖音收藏", "灵感"])


class RefusalTests(ArchiveCase):
    def test_a_deleted_work_is_remembered_and_asked_for_only_on_request(self):
        wire = online(self, {"iesdouyin.com": GONE})
        self.assertEqual(self.save(DOUYIN, code=1)["items"][0]["reason"], "not_found")
        self.assertIn("## 打不开的链接", (self.library / "index.md").read_text(encoding="utf-8"))
        self.assertEqual((self.save(DOUYIN, code=1)["counts"], len(wire.seen)), ({"links": 1, "unavailable": 1}, 1))
        wire.answers.update({"iesdouyin.com": [douyin()], **{key: [value] for key, value in DOUYIN_MEDIA.items()}})
        self.assertEqual(self.save(DOUYIN, "--retry")["counts"], {"links": 1, "saved": 1})
        self.assertNotIn("打不开", (self.library / "index.md").read_text(encoding="utf-8"))

    def test_a_note_with_a_fresh_token_gets_a_new_chance(self):
        empty = page("<script>window.__INITIAL_STATE__={}</script>")
        note = page('<script>window.__INITIAL_STATE__={"noteData":{"data":{"noteData":{"noteId":"' + NOTE + '","desc":"还在"}}}}</script>')
        wire = online(self, {"xsec_token=OLD": empty, "xsec_token=NEW": note})
        link = f"https://www.xiaohongshu.com/explore/{NOTE}?xsec_token="
        for _ in range(4):
            out = self.save(link + "OLD", code=1)
        self.assertEqual((len(wire.seen), out["items"][0]["status"]), (3, "unavailable"))
        out = self.save(f"https://www.xiaohongshu.com/explore/{NOTE}", code=1)
        self.assertEqual((out["items"][0]["reason"], len(wire.seen)), ("share_link_needed", 3))
        self.assertEqual(self.save(link + "NEW")["counts"], {"links": 1, "saved": 1})

    def test_a_newer_token_further_down_the_list_helps_the_older_one(self):
        empty = page("<script>window.__INITIAL_STATE__={}</script>")
        note = page('<script>window.__INITIAL_STATE__={"noteData":{"data":{"noteData":{"noteId":"' + NOTE + '","desc":"还在"}}}}</script>')
        wire = online(self, {"xsec_token=OLD": empty, "xsec_token=NEW": note})
        link = f"https://www.xiaohongshu.com/explore/{NOTE}?xsec_token="
        self.assertEqual(self.save(link + "OLD", link + "NEW")["counts"], {"links": 2, "failed": 1, "saved": 1})
        self.assertEqual(self.save(link + "NEW", link + "OLD")["counts"], {"links": 2, "existing": 1, "repeated": 1})
        self.assertEqual(len(wire.seen), 2)

    def test_a_link_that_keeps_failing_is_dropped_after_three_runs(self):
        wire = online(self, {"iesdouyin.com": page("<html>changed</html>")})
        for _ in range(5):
            self.save(DOUYIN, code=1)
        self.assertEqual(len(wire.seen), 3)

    def test_a_lost_connection_is_repeated_and_never_held_against_the_link(self):
        wire = online(self, {"iesdouyin.com": [ConnectionResetError(), douyin()], **DOUYIN_MEDIA})
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "saved": 1})
        wire.answers["iesdouyin.com"] = [ConnectionResetError()]
        out = self.save(works(2)[1], code=1)
        self.assertEqual((out["items"][0]["status"], out["again"]), ("failed", "later"))
        self.assertEqual(json.loads((self.library / "unavailable.json").read_text(encoding="utf-8")), {})

    def test_a_platform_that_refuses_rests_while_the_others_go_on(self):
        wall = page('<script src="https://x/waf-jschallenge/a.js"></script>')
        wire = online(self, {"iesdouyin.com": wall, "fxtwitter": x_answer(x_status(media=None))})
        out = self.save(*works(5), X)
        self.assertEqual(out["counts"], {"links": 6, "remaining": 5, "saved": 1})
        self.assertEqual((sum("iesdouyin" in url for url in wire.urls), out["again"]), (2, "later"))
        self.assertRegex(" ".join(out["next"]), r"抖音这会儿不放行或连不上，还有 5 条。\d\d:\d\d 以后")
        # Running the same command at once leaves the platform in peace. Later, or on request, it is asked again.
        wire.seen.clear()
        self.assertEqual((self.save(*works(5), X)["again"], wire.seen), ("later", []))
        del wire.answers["iesdouyin.com"]
        wire.answers.update({key: [value] for key, value in any_douyin(5).items()})
        with self.minutes_later(31):
            self.assertEqual(self.save(*works(5), "--limit", "1")["counts"]["saved"], 1)
        self.assertEqual(self.save(*works(5))["counts"], {"links": 5, "existing": 1, "saved": 4})

    def test_waiting_for_a_platform_comes_to_an_end(self):
        login = page("", status=403)
        for name, answer in (("wall", page('<script src="https://x/waf-jschallenge/a.js"></script>')), ("login", login), ("network", ConnectionRefusedError())):
            with self.subTest(name=name):
                self.library = self.root / f"kept-{name}"
                online(self, {"iesdouyin.com": answer})
                for turn in range(12):
                    with self.minutes_later(turn * 31):
                        out = self.run_cli_any("save", *works(9))
                    if out.get("again") != "later":
                        break
                self.assertLessEqual(turn, 3)
                self.assertNotIn("again", out)
                self.assertTrue(out["next"])

    def until_done(self, *argv, turns=30):
        """Do what the guide asks an agent to do. Return the number of runs and of waits."""
        waits = 0
        for turn in range(turns):
            with self.minutes_later(waits * 31):
                out = self.run_cli_any("save", *argv)
            waits += out.get("again") == "later"
            if not out.get("again"):
                return turn + 1, waits, out
        self.fail(f"still going after {turns} runs: {out}")

    def test_a_pass_of_retry_gives_every_link_one_chance_and_ends(self):
        wire = online(self, {"iesdouyin.com": page("", status=404)})
        self.until_done(*works(40))
        for _ in range(2):  # every new pass asks again
            wire.seen.clear()
            runs, waits, out = self.until_done(*works(40), "--retry")
            self.assertEqual((runs, waits, out["counts"]), (2, 0, {"links": 40, "unavailable": 40}))
            self.assertEqual(sorted(wire.urls), sorted(set(wire.urls)))
            self.assertEqual(len(wire.urls), 40)

    def test_a_pass_of_retry_ends_in_front_of_a_wall_as_well(self):
        wire = online(self, {"iesdouyin.com": page('<script src="https://x/waf-jschallenge/a.js"></script>')})
        self.until_done(*works(9))
        wire.seen.clear()
        runs, waits, out = self.until_done(*works(9), "--retry")
        self.assertLessEqual((waits, len(wire.seen)), (3, 8))
        self.assertTrue(out["next"])

    def test_a_short_list_survives_a_long_wall(self):
        wire = online(self, {"iesdouyin.com": page('<script src="https://x/waf-jschallenge/a.js"></script>')})
        self.until_done(*works(2))
        wire.answers.update({key: [value] for key, value in any_douyin(2).items()})
        del wire.answers["iesdouyin.com"]
        with self.minutes_later(24 * 60):
            self.assertEqual(self.save(*works(2))["counts"], {"links": 2, "saved": 2})

    def test_a_few_broken_links_at_the_top_do_not_block_the_platform(self):
        links = [f"https://x.com/a/status/10000000{n:02d}" for n in range(12)]
        answers = {f"/thread/10000000{n:02d}": page("", status=500) if n < 4 else x_answer(x_status(f"10000000{n:02d}", media=None)) for n in range(12)}
        online(self, answers)
        runs, waits, out = self.until_done(*links)
        self.assertEqual(len(Library(self.library).rows()), 8)
        self.assertLessEqual(waits, 4)

    def test_a_server_in_trouble_is_no_judgement_about_the_post(self):
        wire = online(self, {"fxtwitter": page("", status=502)})
        for turn in range(5):
            with self.minutes_later(turn * 24 * 60):
                out = self.save(X, code=None)
        self.assertNotIn("删了", " ".join(out["next"]))
        wire.answers["fxtwitter"] = [x_answer(x_status(media=None))]
        with self.minutes_later(9 * 24 * 60):
            self.assertEqual(self.save(X)["counts"], {"links": 1, "saved": 1})

    def notes(self, count, gone=()):
        link = "https://www.xiaohongshu.com/explore/{:024x}?xsec_token=T".format
        empty = page("<script>window.__INITIAL_STATE__={}</script>")

        def note(number):
            return page('<script>window.__INITIAL_STATE__=' + json.dumps({"noteData": {"data": {"noteData": {"noteId": f"{number:024x}", "desc": f"第{number}条"}}}}) + "</script>")
        return [link(n) for n in range(count)], {f"/{n:024x}": empty if n in gone else note(n) for n in range(count)}

    def test_deleted_notes_do_not_make_the_user_wait(self):
        links, answers = self.notes(60, gone=range(3, 60, 7))
        online(self, answers)
        runs, waits, out = self.until_done(*links)
        self.assertEqual((waits, len(Library(self.library).rows())), (0, 51))
        for _ in range(3):
            runs, waits, out = self.until_done(*links)
            self.assertLessEqual(waits, 0)
        self.assertEqual(out["counts"], {"links": 60, "existing": 51, "unavailable": 9})

    def test_a_list_that_lay_too_long_is_to_be_exported_again(self):
        links, answers = self.notes(20, gone=range(20))
        online(self, answers)
        out = self.save(*links)
        self.assertEqual((out["counts"], out["again"]), ({"links": 20, "failed": 3, "remaining": 17}, "later"))
        self.assertIn("重新导出", " ".join(out["next"]))

    def test_one_dead_work_under_two_addresses_is_settled(self):
        pairs = [address for link in works(3) for address in (link, link.replace("/video/", "/note/"))]
        for name, answer in (("deleted", page("", status=404)), ("unclear", page("<html>changed</html>"))):
            with self.subTest(name=name):
                self.library = self.root / f"kept-{name}"
                wire = online(self, {"iesdouyin.com": answer})
                for turn in range(12):
                    with self.minutes_later(turn * 24 * 60):
                        self.save(*pairs, code=None)
                    asked = len(wire.seen)
                self.assertLessEqual(asked, 18)
                wire.seen.clear()
                self.save(*pairs, code=None)
                self.assertEqual(wire.seen, [])

    def test_a_newer_program_asks_a_changed_platform_again_at_once(self):
        wire = online(self, {"iesdouyin.com": page("<html>changed</html>")})
        self.save(*works(4))
        wire.answers.update({key: [value] for key, value in any_douyin(4).items()})
        del wire.answers["iesdouyin.com"]
        self.assertEqual(self.save(*works(4))["counts"], {"links": 4, "remaining": 4})
        with patch.object(save, "__version__", "99"):
            self.assertEqual(self.save(*works(4))["counts"], {"links": 4, "saved": 4})

    def test_retry_asks_again_and_still_stops_in_front_of_a_wall(self):
        wire = online(self, {"iesdouyin.com": page('<script src="https://x/waf-jschallenge/a.js"></script>')})
        self.save(*works(9))
        wire.seen.clear()
        self.save(*works(9), "--retry")
        self.assertEqual(len(wire.seen), 2)

    def test_one_wall_at_the_end_of_the_list_still_asks_for_a_later_run(self):
        wire = online(self, {**any_douyin(1), "share/video/7000000000000000002/": page('<script src="https://x/waf-jschallenge/a.js"></script>')})
        out = self.save(*works(2))
        self.assertEqual((out["counts"], out["again"]), ({"links": 2, "saved": 1, "remaining": 1}, "later"))
        wire.seen.clear()
        self.assertEqual((self.save(*works(2))["again"], wire.seen), ("later", []))

    def test_a_link_that_meets_a_wall_while_others_pass_is_given_up_in_the_end(self):
        odd = f"https://mp.weixin.qq.com/s/{SHORT_ID[::-1]}"
        verify = page("<title>环境异常</title><p>完成验证后即可继续访问</p>")
        fine = [f"https://mp.weixin.qq.com/s/{SHORT_ID}{n}" for n in range(9)]
        wire = online(self, {SHORT_ID[::-1]: verify, "mp.weixin.qq.com": lambda: page(article_html(with_meta=False, body="<p>" + "字" * 40 + "</p>"))})
        for number in range(5):
            with self.minutes_later(number * 31):
                out = self.save(odd, fine[number], "--media", "none")
        self.assertEqual((sum(SHORT_ID[::-1] in url for url in wire.urls), "again" in out), (3, False))

    def test_a_changed_page_asks_for_an_update_and_not_for_patience(self):
        wire = online(self, {"iesdouyin.com": page("<html>changed</html>")})
        out = self.save(*works(9), code=0)
        self.assertEqual((out["counts"], len(wire.seen), "again" in out), ({"links": 9, "failed": 3, "remaining": 6}, 3, False))
        self.assertIn("改版", " ".join(out["next"]))
        out = self.save(*works(9))  # said again, not forgotten, when the command is repeated at once
        self.assertEqual((len(wire.seen), "again" in out, "改版" in " ".join(out["next"])), (3, False, True))

    def test_an_unreachable_platform_does_not_hold_up_the_list(self):
        posts = [f"https://x.com/a/status/10000000{n:02d}" for n in range(9)]
        wire = online(self, {"fxtwitter": ConnectionRefusedError(), **any_douyin(2)})
        out = self.save(*posts, *works(2), "--limit", "6")
        self.assertEqual((out["counts"], out["again"]), ({"links": 11, "failed": 3, "remaining": 6, "saved": 2}, "later"))
        self.assertEqual(sum("fxtwitter" in url for url in wire.urls), 6)  # three posts, each with one more try

    def test_what_is_stored_stays_when_the_original_disappears(self):
        wire = online(self, {"iesdouyin.com": [douyin(), GONE], **DOUYIN_MEDIA, "douyinvod.com": page("", status=503)})
        row = self.save(DOUYIN)["items"][0]
        self.assertEqual(row["missing"], ["videos:1:server_error"])
        self.save(DOUYIN, code=1)
        before = len(wire.seen)
        self.assertEqual((self.save(DOUYIN)["counts"], len(wire.seen)), ({"links": 1, "existing": 1}, before))
        self.assertIn("一条测试视频", self.item(row)[0])
        self.assertNotIn("打不开", (self.library / "index.md").read_text(encoding="utf-8"))

    def test_an_odd_answer_costs_one_work(self):
        online(self, {**any_douyin(2), "fxtwitter": x_answer(x_status(media=None))})
        with patch.object(save.READERS["douyin"], "read", side_effect=KeyError("SECRET")):
            out = self.save(DOUYIN, X)
        self.assertEqual([row["status"] for row in out["items"]], ["failed", "saved"])
        self.assertNotIn("SECRET", json.dumps(out))

    def test_a_nearly_full_disk_stops_the_run_before_it_starts_a_work(self):
        wire = online(self, any_douyin(2))
        with patch.object(save.shutil, "disk_usage") as usage:
            usage.return_value.free = 10 ** 6
            out = self.save(*works(2))
        self.assertEqual((out["counts"], wire.seen), ({"links": 2, "remaining": 2}, []))
        self.assertEqual(save.SPARE, 1024 ** 3)
        self.assertIn("磁盘", out["next"][0])


class InterruptionTests(ArchiveCase):
    def test_one_stubborn_video_does_not_hold_up_the_list_for_ever(self):
        wire = online(self, {"video_id=slow": KeyboardInterrupt(), **any_douyin(4), "share/video/7000000000000000001/": douyin(
            video={"play_addr": {"url_list": ["https://aweme.snssdk.com/play?video_id=slow"]}})})
        self.save(*works(4), code=130)  # killed while it loads the first one
        self.assertEqual(self.save(*works(4), "--limit", "3")["counts"], {"links": 4, "saved": 3, "remaining": 1})  # the others come first now
        for _ in range(2):
            self.save(*works(4), code=130)
        out = self.save(*works(4))
        self.assertEqual((out["counts"], out["existing_but_incomplete"], "again" in out), ({"links": 4, "existing": 4}, 1, False))
        self.assertIn("--retry", " ".join(out["next"]))
        self.assertEqual(sum("video_id=slow" in url for url in wire.urls), 3)

    def test_retry_brings_back_a_file_that_disappeared(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        row = self.save(DOUYIN)["items"][0]
        (self.library / row["path"] / "video.mp4").unlink()
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})  # perhaps on purpose
        self.assertEqual(self.save(DOUYIN, "--retry")["counts"], {"links": 1, "saved": 1})
        self.assertIn("video.mp4", self.files(row))

    def test_the_text_survives_and_the_next_run_completes_it(self):
        wire = online(self, {**any_douyin(2), "douyinvod.com": KeyboardInterrupt()})
        out = self.save(*works(2), code=130)
        self.assertEqual(out["error"], "interrupted")
        row = Library(self.library).rows()[0]
        self.assertIn("一条测试视频", (self.library / row["path"] / "content.md").read_text(encoding="utf-8"))
        self.assertEqual((row["missing"], row["videos"]), (["videos:1:interrupted"], 0))
        record = json.loads(next((self.library / "runs").iterdir()).read_text(encoding="utf-8"))
        self.assertEqual([item["status"] for item in record["items"]], ["interrupted", "remaining"])
        self.assertIn("一条测试视频", (self.library / "index.md").read_text(encoding="utf-8"))
        wire.answers["douyinvod.com"] = [clip]
        self.assertEqual(self.save(*works(2))["counts"], {"links": 2, "saved": 2})
        self.assertEqual(len(list((self.library / "items/douyin").iterdir())), 2)

    def test_what_another_run_stored_a_moment_ago_counts(self):
        wire = online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.save(DOUYIN)
        self.library.rename(self.root / "other")
        self.save(X.replace("x.com/someone", "example.com"), code=1)  # an empty library
        real = Library.locked

        @contextmanager
        def late(library):
            with real(library):  # the other run ended while this one was waiting to begin
                (self.root / "other/items/douyin").rename(library.root / "items/douyin")
                yield
        wire.seen.clear()
        with patch.object(Library, "locked", late):
            self.assertEqual((self.save(DOUYIN)["counts"], wire.seen), ({"links": 1, "existing": 1}, []))

    def test_a_second_writer_is_turned_away(self):
        online(self, {"iesdouyin.com": douyin(), **DOUYIN_MEDIA})
        self.save(DOUYIN)
        with Library(self.library).locked():
            self.assertEqual(self.save(DOUYIN, code=2)["error"], "busy")
        self.assertEqual(self.save(DOUYIN)["counts"], {"links": 1, "existing": 1})


if __name__ == "__main__":
    unittest.main()
