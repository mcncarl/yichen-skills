"""X posts, threads and Articles. Contents are invented."""
import time
import unittest

from content_archive.files import SaveError
from content_archive.net import Session
from content_archive.readers import READERS, identify, x

from .wire import X, data, online, page, x_answer, x_status

TAG = "<img src=https://evil.example/t.png>"


class XTests(unittest.TestCase):
    def read(self, answer, link=X):
        self.wire = online(self, {"api.fxtwitter.com": answer})
        return x.read(identify(link), Session(READERS["x"].HOSTS))

    def test_a_single_post(self):
        post = self.read(x_answer(x_status()))
        self.assertEqual((post.kind, post.body), ("images", "第一行\n第二行\n\n![](https://pbs.twimg.com/media/a.jpg?name=orig)"))
        self.assertEqual((post.author, post.handle, post.url, post.metrics), ("某人", "someone", X, {"likes": 3}))  # unknown views stay out
        self.assertEqual(self.wire.urls, ["https://api.fxtwitter.com/2/thread/1234567890"])

    def test_a_thread_stays_together_wherever_the_link_points(self):
        rows = [x_status("1000000001", text="开头", media=None), x_status("1000000002", text="中间"), x_status("1000000003", text="结尾", media=None),
                x_status("1000000009", text="别人的话", author={"screen_name": "stranger"})]
        post = self.read(x_answer(*rows, wanted="1000000002"), "https://x.com/someone/status/1000000002")
        self.assertEqual((post.id, post.kind, post.posts), ("1000000002", "thread", ["1000000001", "1000000002", "1000000003"]))
        self.assertEqual([part.split("\n\n")[1] for part in post.body.split("\n\n---\n\n")], ["开头", "中间", "结尾"])
        self.assertIn("[2/3](https://x.com/someone/status/1000000002)", post.body)
        self.assertNotIn("别人的话", post.body)

    def test_polls_quotes_and_videos_belong_to_the_post(self):
        video = {"url": "https://video.twimg.com/low.mp4", "thumbnail_url": "https://pbs.twimg.com/t.jpg", "formats": [
            {"container": "m3u8", "url": "https://video.twimg.com/a.m3u8", "bitrate": 9999}, {"container": "mp4", "url": "https://video.twimg.com/high.mp4", "bitrate": 900},
            {"container": "mp4", "url": "https://video.twimg.com/mid.mp4", "bitrate": 500}]}
        post = self.read(x_answer(x_status(
            media={"videos": [video]}, poll={"choices": [{"label": "选项甲", "percentage": 60}, {"label": "选项乙", "percentage": 40}], "total_votes": 10},
            quote={"id": "42", "text": "被引用", "author": {"screen_name": "q"}, "media": {
                "photos": [{"url": "https://pbs.twimg.com/media/q.jpg"}], "videos": [{"url": "https://video.twimg.com/quoted.mp4"}]}})))
        self.assertEqual((post.kind, post.videos, post.cover, post.images), (
            "video", ["https://video.twimg.com/high.mp4", "https://video.twimg.com/quoted.mp4"], "https://pbs.twimg.com/t.jpg", ["https://pbs.twimg.com/media/q.jpg"]))
        self.assertIn("投票（共 10 票）：\n\n- 选项甲（60%）\n- 选项乙（40%）", post.body)
        self.assertIn("> 引用 @q：\n> 被引用\n> ![](https://pbs.twimg.com/media/q.jpg)\n> https://x.com/q/status/42", post.body)
        self.assertEqual(self.read(x_answer(x_status(poll={"choices": "?"}))).notes, ["article:poll_unreadable"])

    def test_the_best_version_up_to_720p_comes_first(self):
        def version(size, bitrate):
            return {"container": "mp4", "url": f"https://video.twimg.com/ext/{size}/v.mp4", "bitrate": bitrate}
        sizes = [version("3840x2160", 25128000), version("640x360", 832000), version("1920x1080", 10368000), version("1280x720", 2176000)]
        post = self.read(x_answer(x_status(media={"videos": [{"url": sizes[0]["url"], "formats": sizes}]})))
        self.assertEqual((post.videos, post.smaller), ([sizes[3]["url"]], {sizes[3]["url"]: [sizes[1]["url"]]}))
        post = self.read(x_answer(x_status(media={"videos": [{"url": sizes[0]["url"], "formats": [version("5120x2880", 40000000), sizes[0]]}]})))
        self.assertEqual((post.videos, post.smaller), ([sizes[0]["url"]], {}))  # nothing smaller exists
        portrait = version("720x1280", 2176000)
        self.assertEqual(self.read(x_answer(x_status(media={"videos": [{"url": "", "formats": [version("1080x1920", 10368000), portrait]}]}))).videos, [portrait["url"]])

    def article(self, blocks, entities=(), media_entities=()):
        return {"title": "长文", "content": {"blocks": blocks, "entityMap": [{"key": k, "value": v} for k, v in entities]}, "media_entities": list(media_entities)}

    def test_an_article_keeps_structure_links_styles_and_embeds(self):
        essay = self.article(
            [{"type": "header-two", "text": "小标题"},
             {"type": "unstyled", "text": "🚀看这里 重点 ", "entityRanges": [{"key": "0", "offset": 2, "length": 3}], "inlineStyleRanges": [{"style": "Bold", "offset": 6, "length": 3}]},
             {"type": "ordered-list-item", "text": "一"}, {"type": "ordered-list-item", "text": "二"}, {"type": "blockquote", "text": "引\n用"},
             {"type": "atomic", "text": " ", "entityRanges": [{"key": "1", "offset": 0, "length": 1}]}, {"type": "atomic", "text": " ", "entityRanges": [{"key": "2", "offset": 0, "length": 1}]}],
            [("0", {"type": "LINK", "data": {"url": "https://example.com/a(b)"}}), ("1", {"type": "TWEET", "data": {"tweetId": "42"}}), ("2", {"type": "MEDIA", "data": {"mediaItems": [{"mediaId": "99887766"}]}})],
            [{"media_id": "3_99887766", "media_info": {"original_img_url": "https://pbs.twimg.com/media/z.jpg"}}])
        post = self.read(x_answer(x_status(article=essay)))
        self.assertEqual((post.kind, post.title, post.notes, post.images), ("article", "长文", [], ["https://pbs.twimg.com/media/z.jpg"]))
        self.assertEqual(post.body.split("\n\n"), ["## 小标题", "🚀[看这里](https://example.com/a(b%29) **重点** ", "1. 一", "2. 二", "> 引\n> 用",
                                                   "[嵌入的帖子](https://x.com/i/status/42)", "![](https://pbs.twimg.com/media/z.jpg)"])

    def test_the_videos_of_an_article_are_numbered_where_they_stand(self):
        def block(key):
            return {"type": "atomic", "text": " ", "entityRanges": [{"key": key, "offset": 0, "length": 1}]}

        def clip(number):
            return {"media_id": number, "media_info": {"__typename": "ApiVideo", "preview_image": {"original_img_url": f"https://pbs.twimg.com/{number}.jpg"}, "variants": [
                {"content_type": "application/x-mpegURL", "url": "https://video.twimg.com/list.m3u8"}, {"bit_rate": 256000, "content_type": "video/mp4", "url": f"https://video.twimg.com/{number}-low.mp4"},
                {"bit_rate": 832000, "content_type": "video/mp4", "url": f"https://video.twimg.com/{number}-high.mp4"}]}}
        essay = self.article([{"text": "开头"}, block("1"), {"text": "中间"}, block("2")],
                             [(key, {"type": "MEDIA", "data": {"caption": note, "mediaItems": [{"mediaId": number}]}}) for key, number, note in (("1", "11111111", "演示"), ("2", "22222222", ""))],
                             [clip("22222222"), clip("11111111")])
        post = self.read(x_answer(x_status(article=essay)))
        self.assertEqual(post.videos, ["https://video.twimg.com/11111111-high.mp4", "https://video.twimg.com/22222222-high.mp4"])
        self.assertEqual(post.body.split("\n\n"), ["开头", "![视频 1：演示](https://pbs.twimg.com/11111111.jpg)", "中间", "![视频 2](https://pbs.twimg.com/22222222.jpg)"])
        self.assertEqual((post.notes, post.images, post.cover), ([], ["https://pbs.twimg.com/11111111.jpg", "https://pbs.twimg.com/22222222.jpg"], None))

    def test_an_incomplete_article_says_so(self):
        essay = self.article([{"type": "unstyled", "text": "可读"}, {"type": "atomic", "text": " ", "entityRanges": [{"key": "9", "offset": 0, "length": 1}]}, {"type": "poll", "text": "x"}, "junk"])
        post = self.read(x_answer(x_status(article=essay)))
        self.assertIn("可读", post.body)
        self.assertEqual(post.notes, ["article:block:poll", "article:block_invalid", "article:embed:None"])
        self.assertEqual(self.read(x_answer(x_status(article={"title": "空", "content": None}))).notes, ["article:body_missing"])

    def test_less_common_elements_seen_in_real_articles(self):
        def at(key, length=1):
            return [{"key": key, "offset": 0, "length": length}]
        essay = self.article(
            [{"text": "可读"}, {"type": "atomic", "text": "", "entityRanges": [], "data": {}}, {"type": "atomic", "text": "🏅8,849", "entityRanges": at("1")},
             {"type": "atomic", "text": " ", "entityRanges": at("2")}, {"text": "help@example.com", "entityRanges": at("3", 16)}, {"type": "atomic", "text": " ", "entityRanges": at("4")}],
            [("1", {"type": "TWEMOJI", "data": {"url": "https://abs.twimg.com/emoji/v2/svg/1f3c5.svg"}}), ("2", {"type": "LINK", "data": {"url": "https://example.com/bot"}}),
             ("3", {"type": "LINK", "data": {"url": "mailto:help@example.com"}}), ("4", {"type": "LINK", "data": {"url": "javascript:alert(1)"}})])
        post = self.read(x_answer(x_status(article=essay)))
        self.assertEqual(post.body.split("\n\n"), ["可读", "🏅8,849", "[https://example.com/bot](https://example.com/bot)", "help@example.com"])
        self.assertEqual(post.notes, ["article:embed:LINK"])  # the last one, which leads to no page
        essay = self.article(
            [{"text": "写信给我", "entityRanges": at("3", 4)}, {"type": "atomic", "text": "卡片旁边的话", "entityRanges": at("2")}, {"type": "atomic", "text": "", "entityRanges": [], "data": {"kind": "chart"}}],
            [("2", {"type": "LINK", "data": {"url": "https://example.com/bot"}}), ("3", {"type": "LINK", "data": {"url": "mailto:help@example.com?subject=x"}})])
        post = self.read(x_answer(x_status(article=essay)))
        self.assertEqual(post.body.split("\n\n"), ["写信给我（help@example.com）", "[https://example.com/bot](https://example.com/bot)", "卡片旁边的话"])
        self.assertEqual(post.notes, ["article:embed:None"])  # an element with data that nobody understood

    def test_foreign_text_never_becomes_live_html(self):
        shown = TAG.replace("<", "&lt;")
        essay = self.article([{"text": "看 " + TAG}, {"type": "code-block", "text": "```\n" + TAG}])
        body = self.read(x_answer(x_status(article=essay))).body
        self.assertIn("看 " + shown, body)
        self.assertIn("````\n```\n" + TAG + "\n````", body)
        self.assertIn(shown, self.read(x_answer(x_status(text=TAG))).body)
        raw = "<script>alert(1)</script>\n[a](javascript:alert(1)) [b](https://ok.example)\n```html\n<b>code</b>\n```\n<iframe src=x>\n[c]: data:text/html,x"
        essay = self.article([{"type": "atomic", "text": " ", "entityRanges": [{"key": "1", "offset": 0, "length": 1}]},
                              {"text": "点我", "entityRanges": [{"key": "2", "offset": 0, "length": 2}]}],
                             [("1", {"type": "MARKDOWN", "data": {"markdown": raw}}), ("2", {"type": "LINK", "data": {"url": "javascript:alert(2)"}})])
        body = self.read(x_answer(x_status(article=essay))).body
        self.assertNotRegex(body, r"<script|<iframe|\]\(\s*javascript:|(?m:^\s*\[c\]:)")
        self.assertIn("[b](https://ok.example)\n```html\n<b>code</b>\n```", body)  # code is shown, never run
        # A path without a host would point at the reader's own files.
        raw = "![图一](figure-04.png) ![图二](../../../.ssh/id.png \"x\") [段落](#two) [e]: ../notes.md\n[f]: /etc/hosts\n[g]: https://ok.example\n然后](说明) 完"
        essay = self.article([{"type": "atomic", "text": " ", "entityRanges": [{"key": "1", "offset": 0, "length": 1}]}], [("1", {"type": "MARKDOWN", "data": {"markdown": raw}})])
        body = self.read(x_answer(x_status(article=essay))).body
        self.assertNotRegex(body, r"\]\((?!https?://|#)|(?m:^\[f\]:)")
        self.assertIn("[g]: https://ok.example", body)
        self.assertIn("[段落](#two)", body)
        # It is made harmless, not thrown away. What looks like a link is often none.
        raw = "正文[^1]。\n[^1]: 数据来自 2025 年年报第 12 页\n[注意]: 先备份再升级\n[doc](<https://example.com/a>) f[i](x)"
        essay = self.article([{"type": "atomic", "text": " ", "entityRanges": [{"key": "1", "offset": 0, "length": 1}]}], [("1", {"type": "MARKDOWN", "data": {"markdown": raw}})])
        body = self.read(x_answer(x_status(article=essay))).body
        for words in ("[^1]: 数据来自 2025 年年报第 12 页", "先备份再升级", "https://example.com/a", "f[i]", "(x)"):
            self.assertIn(words, body)
        essay["content"]["entityMap"][0]["value"]["data"]["markdown"] = "[a](\n/etc/hosts)\n> [c]: /etc/hosts\n- [d]: ../x.md\n[e\nf]: ../y.md\n数组[0]: 第一个"
        body = self.read(x_answer(x_status(article=essay))).body
        self.assertEqual(body.split("\n"), ["[a]\\(", "/etc/hosts)", "> [c]\\: /etc/hosts", "- [d]\\: ../x.md", "[e", "f]\\: ../y.md", "数组[0]\\: 第一个"])
        essay["content"]["entityMap"][0]["value"]["data"]["markdown"] = "[^1]: /etc/hosts\n[^2]: https://ok.example\n[^3]: 见 官网"
        self.assertEqual(self.read(x_answer(x_status(article=essay))).body, "[^1]\\: /etc/hosts\n[^2]: https://ok.example\n[^3]: 见 官网")

    def test_code_ends_where_every_program_sees_its_end(self):
        """What this program takes for code is left alone, so a reader's program must not see it any other way."""
        def shown(raw):
            essay = self.article([{"type": "atomic", "text": " ", "entityRanges": [{"key": "1", "offset": 0, "length": 1}]}], [("1", {"type": "MARKDOWN", "data": {"markdown": raw}})])
            return self.read(x_answer(x_status(article=essay))).body
        self.assertEqual(shown("```python title\na[b](c) <b>\n```"), "```python\na[b](c) <b>\n```")
        self.assertEqual(shown("> ```js\n> h[k](e)\n>  <i>\n> ```\n> 好"), "```js\nh[k](e)\n <i>\n```\n> 好")
        self.assertEqual(shown("~~~\n```\n<b>\n~~~"), "````\n```\n<b>\n````")
        self.assertEqual(shown("```\n<b>"), "```\n<b>\n```")  # never closed
        live = "<img src=x onerror=alert(1)>"
        for raw in ("> ```\n" + live, "```\n```js\n```\n" + live, "```x```\n" + live, "字\n\n    ```\n" + live, "字\n\n\t```\n" + live, "> > ```\n> a\n" + live,
                    "```\n> ```\n```\n" + live, "~~~\n```\n~~~\n" + live, "```` \n```\n````\n" + live, "\\`" + live + "`", "`a\nb` " + live + " `c"):
            with self.subTest(raw=raw[:24]):
                self.assertIn(live.replace("<", "&lt;"), shown(raw))
        for raw in ("> " * 5000 + "x", "[^" * 40000, "[^1]:" * 16000, "](<http://" * 20000, "- " * 20000 + "]:", "`" * 30000 + "x"):
            began = time.monotonic()
            shown(raw)
            self.assertLess(time.monotonic() - began, 2, raw[:10])

    def test_refusals(self):
        cases = ((page("{}", status=404), "not_found"), (page("{}", status=401), "not_found"), (data({"code": 200, "status": {"type": "tombstone"}}), "not_found"), (page("", status=429), "rate_limited"),
                 (page("", status=503), "server_error"), (page("no json"), "unexpected_response"), (x_answer(x_status("42")), "target_mismatch"))
        for answer, code in cases:
            with self.subTest(code=code), self.assertRaises(SaveError) as caught:
                self.read(answer)
            self.assertEqual(caught.exception.code, code)


if __name__ == "__main__":
    unittest.main()
