"""X posts, threads and Articles. Contents are invented."""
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
        self.assertNotRegex(body, "<script|<iframe|javascript:|data:text")
        self.assertIn("[b](https://ok.example)\n```html\n<b>code</b>\n```", body)  # code is shown, never run

    def test_refusals(self):
        cases = ((page("{}", status=404), "not_found"), (page("{}", status=401), "not_found"), (data({"code": 200, "status": {"type": "tombstone"}}), "not_found"), (page("", status=429), "rate_limited"),
                 (page("", status=503), "server_error"), (page("no json"), "unexpected_response"), (x_answer(x_status("42")), "target_mismatch"))
        for answer, code in cases:
            with self.subTest(code=code), self.assertRaises(SaveError) as caught:
                self.read(answer)
            self.assertEqual(caught.exception.code, code)


if __name__ == "__main__":
    unittest.main()
