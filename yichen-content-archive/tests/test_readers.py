"""Every platform's page shape with invented content, and what each reader does when the content is missing."""
import json
import unittest

from content_archive.files import SaveError
from content_archive.net import Session, allowed
from content_archive.posts import assigned, clean, count, embedded, headline, prose, spoken, stamp
from content_archive.readers import READERS, identify

from .wire import DOUYIN, Answer, data, douyin, moved, online, page, router

NOTE = "64b8f0a1000000001203e0ab"
VTT = "WEBVTT\n\n1\n00:00:01.000 --> 00:00:02.000\n第一句\n\n2\n00:00:02.000 --> 00:00:03.000\n第一句\n\n00:00:03.000 --> 00:00:04.000\n<b>第二句</b> &amp; 完\n"


class ReaderCase(unittest.TestCase):
    def read(self, link, answers):
        work = identify(link)
        reader = READERS[work.platform]
        self.wire = online(self, answers)
        return reader.read(work, Session(reader.HOSTS))

    def refuses(self, link, answers, code):
        with self.assertRaises(SaveError) as caught:
            self.read(link, answers)
        self.assertEqual(caught.exception.code, code)
        return caught.exception


class DouyinTests(ReaderCase):
    def test_a_video(self):
        post = self.read(DOUYIN, {"iesdouyin.com": douyin()})
        self.assertEqual((post.kind, post.body, post.author, post.duration, post.published_at), ("video", "一条测试视频 #测试", "某作者", 12, "2025-12-17T19:33:20Z"))
        self.assertEqual((len(post.videos), post.images, post.tags, post.metrics), (1, [], ["测试"], {"likes": 5, "comments": 0}))
        self.assertIn("playwm", post.videos[0])
        item = {"play_addr": {"url_list": ["https://aweme.snssdk.com/play?video_id=v&ratio=720p&line=0"]}}
        post = self.read(DOUYIN, {"iesdouyin.com": douyin(video=item)})
        self.assertEqual(post.mirrors, {post.videos[0]: ["https://aweme.snssdk.com/play?video_id=v&ratio=720p&line=1"]})
        self.assertEqual(post.smaller, {post.videos[0]: ["https://aweme.snssdk.com/play?video_id=v&ratio=540p&line=0"]})

    def test_a_picture_post_keeps_every_picture_and_not_its_background_music(self):
        images = [{"url_list": [f"https://p3-sign.douyinpic.com/{n}.webp", "https://other"]} for n in range(3)]
        post = self.read(DOUYIN.replace("video", "note"), {"iesdouyin.com": douyin(images=images)})
        self.assertEqual((post.kind, post.images, post.videos, post.cover), ("images", [f"https://p3-sign.douyinpic.com/{n}.webp" for n in range(3)], [], None))
        self.assertEqual(post.url, DOUYIN.replace("video", "note"))

    def test_deleted_blocked_and_changed_pages_are_told_apart(self):
        gone = router({"item_list": [], "filter_list": [{"aweme_id": "7000000000000000001", "filter_reason": "SYSTEM_ITEM_NOT_EXIST"}]})
        self.refuses(DOUYIN, {"iesdouyin.com": gone}, "not_found")
        for why, code in (("status_self_see", "not_found"), ("status_audit_self_see", "not_found"), (None, "not_found"), ("something_new_low_version", "not_available")):
            row = router({"item_list": [], "filter_list": [{"aweme_id": "7000000000000000001", "filter_reason": why}]})
            self.refuses(DOUYIN, {"iesdouyin.com": row}, code)
        # A living article is filtered out as well, since the public page cannot show it. It must not pass for deleted.
        article = router({"item_list": [], "filter_list": [{"aweme_id": "7000000000000000001", "filter_reason": "long_article_low_version"}]})
        for link in (DOUYIN, DOUYIN.replace("video", "article")):
            self.assertIn("文章", self.refuses(link, {"share/video/7000000000000000001": article}, "unsupported").message)
        self.refuses(DOUYIN, {"iesdouyin.com": page('<script src="https://lf-waf-js.example/obj/waf-jschallenge/out.js"></script>')}, "rate_limited")
        self.refuses(DOUYIN, {"iesdouyin.com": page("<html>something new</html>")}, "unexpected_response")
        self.refuses(DOUYIN, {"iesdouyin.com": douyin(number="7000000000000000002")}, "unexpected_response")


class XiaohongshuTests(ReaderCase):
    link = f"https://www.xiaohongshu.com/explore/{NOTE}?xsec_token=T%3D&xsec_source=pc_collect"

    def state(self, **changes):
        note = {"noteId": NOTE, "title": "标题", "desc": "正文 #话题[话题]#", "type": "normal", "time": 1766000000000, "user": {"nickName": "某人", "userId": "u"},
                "interactInfo": {"likedCount": "1.2万", "commentCount": "3", "collectedCount": "", "shareCount": None}, "tagList": [{"name": "话题"}],
                "imageList": [{"urlDefault": f"https://sns-webpic-qc.xhscdn.com/{n}!h5_1080jpg"} for n in range(12)], **changes}
        return page("<script>window.__INITIAL_STATE__=" + json.dumps({"noteData": {"data": {"noteData": note}}, "x": "undefined: kept"})[:-1]
                    + ',"y":undefined,"z":new Map([["a",1]])}</script>')

    def test_a_picture_note(self):
        post = self.read(self.link, {"/discovery/item/" + NOTE: self.state()})
        self.assertEqual((post.kind, post.title, post.body, len(post.images), post.videos), ("images", "标题", "正文 #话题", 12, []))
        self.assertEqual(post.metrics, {"likes": "1.2万", "comments": 3})  # rounded numbers stay as written, unknown ones stay out
        self.assertIn("xsec_token=T%3D&xsec_source=pc_collect", self.wire.urls[0])

    def test_a_video_note_brings_its_captions(self):
        tracks = {"video": {"subtitles": {"en": [{"url": "https://sns-subtitle.xhscdn.com/en.srt", "language": "en"}],
                                          "source": [{"url": "https://sns-subtitle.xhscdn.com/zh.srt", "language": "zh-CN"}]}}}
        video = {"media": {"stream": {"h264": [], "h265": [{"masterUrl": "", "backupUrls": ["https://sns-video-bd.xhscdn.com/v.mp4"]}]}},
                 "capa": {"duration": 33}, "mediaV2": json.dumps(tracks)}
        post = self.read(self.link, {"/discovery/item/": self.state(video=video), "zh.srt": page(VTT)})
        self.assertEqual((post.kind, post.videos, post.images, post.duration), ("video", ["https://sns-video-bd.xhscdn.com/v.mp4"], [], 33))
        self.assertEqual((post.captions, bool(post.cover)), ("第一句\n第二句 & 完", True))
        for odd in ("not json", 5, json.dumps({"video": {"subtitles": "none"}})):
            with self.subTest(odd=odd):
                self.assertIsNone(self.read(self.link, {"/discovery/item/": self.state(video={**video, "mediaV2": odd})}).captions)

    def test_readers_abroad_get_other_servers(self):
        self.assertTrue(allowed("http://sns-v11.rednotecdn.com/stream/v.mp4", READERS["xiaohongshu"].MEDIA))  # seen from the United States

    def test_a_link_without_its_token_is_refused_before_any_request(self):
        self.refuses(f"https://www.xiaohongshu.com/explore/{NOTE}", {}, "share_link_needed")

    def test_missing_notes_and_login_pages(self):
        self.refuses(self.link, {"/discovery/item/": page("<script>window.__INITIAL_STATE__={}</script>")}, "not_available")
        self.refuses(self.link, {"/discovery/item/": self.state(noteId="f" * 24)}, "not_available")
        self.refuses(self.link, {"/discovery/item/": self.state(type="video")}, "unexpected_response")  # a video note without its video
        for code, reason in (("300031", "not_available"), ("300012", "rate_limited")):
            answers = {"/discovery/item/": moved(f"https://www.xiaohongshu.com/404/sec_1?error_code={code}"), "/404/": page("")}
            self.refuses(self.link, answers, reason)
        self.refuses(self.link, {"/discovery/item/": moved("https://www.xiaohongshu.com/website-login/captcha?x=1"), "/website-login/": page("")}, "rate_limited")


class KuaishouTests(ReaderCase):
    link = "https://www.kuaishou.com/short-video/3x9n9td8cgjbr2e"

    def test_a_video_and_a_picture_set(self):
        photo = {"caption": "说明", "userName": "某人", "timestamp": 1766000000000, "duration": 84000, "viewCount": 9, "mainMvUrls": [{"url": "https://k0u.a.kwimgs.com/v.mp4"}],
                 "coverUrls": [{"url": "https://p2.a.yximgs.com/c.jpg"}]}
        post = self.read(self.link, {"/photo/simple/info": data({"result": 1, "photo": photo})})
        self.assertEqual((post.kind, post.videos, post.duration, post.cover, post.metrics), ("video", ["https://k0u.a.kwimgs.com/v.mp4"], 84, "https://p2.a.yximgs.com/c.jpg", {"views": 9}))
        self.assertEqual(json.loads(self.wire.seen[0][2]), {"photoId": "3x9n9td8cgjbr2e", "isLongVideo": False})
        atlas = {"list": ["/ufile/atlas/1.webp", "/ufile/atlas/2.webp"], "cdn": ["tx2.a.kwimgs.com"]}
        post = self.read(self.link, {"/photo/simple/info": data({"result": 1, "photo": photo, "atlas": atlas})})
        self.assertEqual((post.kind, post.images, post.videos), ("images", ["https://tx2.a.kwimgs.com/ufile/atlas/1.webp", "https://tx2.a.kwimgs.com/ufile/atlas/2.webp"], []))

    def test_a_missing_work(self):
        self.refuses(self.link, {"/photo/simple/info": data({"result": 205, "error_msg": "作品不存在，可能已经被删除。"})}, "not_found")
        self.refuses(self.link, {"/photo/simple/info": data({"result": 1, "photo": {"caption": "只剩文字"}})}, "not_available")
        self.assertIn("审核", self.refuses(self.link, {"/photo/simple/info": data({"result": 226, "error_msg": "作品在审核中，请稍后观看。"})}, "not_available").message)
        self.refuses(self.link, {"/photo/simple/info": page("", status=503)}, "server_error")
        other = {"caption": "别的作品", "share_info": "userId=3x&photoId=3xother0000000", "mainMvUrls": [{"url": "https://k0u.a.kwimgs.com/v.mp4"}]}
        self.refuses(self.link, {"/photo/simple/info": data({"result": 1, "photo": other})}, "target_mismatch")


class WeiboTests(ReaderCase):
    link = "https://m.weibo.cn/detail/5000000000000001"
    visitor = {"genvisitor2": page('visitor_gray_callback({"data":{"tid":"T+1"}})'), "visitor/visitor": page("ok", Set_Cookie="SUB=anon; domain=.weibo.com; path=/")}

    def row(self, number="5000000000000001", **changes):
        return {"idstr": number, "mblogid": "PabcdEfgh", "text_raw": "短", "user": {"screen_name": "某人"}, "created_at": "Tue Dec 23 14:10:10 +0800 2026",
                "attitudes_count": 1, "comments_count": 2, "reposts_count": 3, **changes}

    def test_long_text_and_every_picture_in_order(self):
        infos = {name: {"largest": {"url": f"https://wx1.sinaimg.cn/large/{name}.jpg"}} for name in ("b", "a", "c")}
        post = self.read(self.link, {**self.visitor, "statuses/show": data(self.row(isLongText=True, pic_infos=infos, pic_ids=["a", "b", "c"])),
                                     "longtext?id=PabcdEfgh": data({"data": {"longTextContent": "很长的全文"}})})
        self.assertEqual((post.body, post.kind, post.published_at), ("很长的全文", "images", "2026-12-23T06:10:10Z"))
        self.assertEqual([url[-5] for url in post.images], ["a", "b", "c"])
        self.assertEqual(post.metrics, {"likes": 1, "comments": 2, "shares": 3})

    def test_a_repost_keeps_the_original_with_its_media(self):
        origin = self.row("5000000000000000", text_raw="原文\n第二行", user={"screen_name": "原作者"}, page_info={
            "page_pic": "https://wx1.sinaimg.cn/cover.jpg", "media_info": {"stream_url": "https://f.video.weibocdn.com/low.mp4", "mp4_720p_mp4": "https://f.video.weibocdn.com/high.mp4"}})
        post = self.read(self.link, {**self.visitor, "statuses/show": data(self.row(text_raw="转发理由", retweeted_status=origin))})
        self.assertEqual(post.body, "转发理由\n\n> 转发 @原作者：\n> 原文\n> 第二行\n> https://m.weibo.cn/detail/5000000000000000")
        self.assertEqual((post.videos, post.cover), (["https://f.video.weibocdn.com/high.mp4"], "https://wx1.sinaimg.cn/cover.jpg"))

    def test_mixed_pictures_and_videos(self):
        mixed = {"items": [{"type": "pic", "data": {"large": {"url": "https://wx1.sinaimg.cn/1.jpg"}}}, {"type": "video", "data": {"media_info": {"mp4_hd_url": "https://f.video.weibocdn.com/1.mp4"}}}]}
        post = self.read(self.link, {**self.visitor, "statuses/show": data(self.row(mix_media_info=mixed))})
        self.assertEqual((post.images, post.videos), (["https://wx1.sinaimg.cn/1.jpg"], ["https://f.video.weibocdn.com/1.mp4"]))

    def test_the_visitor_is_made_once_per_session(self):
        work = identify(self.link)
        wire = online(self, {**self.visitor, "statuses/show": lambda: data(self.row())})
        session = Session(READERS["weibo"].HOSTS)
        for _ in range(3):
            READERS["weibo"].read(work, session)
        self.assertEqual(sum("genvisitor2" in url for url in wire.urls), 1)

    def test_deleted_login_and_foreign_answers(self):
        self.refuses(self.link, {**self.visitor, "statuses/show": data({"ok": 0, "message": "该微博不存在"})}, "not_found")
        self.refuses(self.link, {**self.visitor, "statuses/show": data({"ok": 0, "message": "系统繁忙"})}, "not_available")
        cut = {**self.visitor, "statuses/show": data(self.row(isLongText=True))}
        for answer in (page("", status=403), data({"ok": 1})):
            post = self.read(self.link, {**cut, "longtext": answer})
            self.assertEqual((post.body, post.notes), ("短", ["text:only_the_beginning"]))
        self.refuses(self.link, {**self.visitor, "statuses/show": data({"ok": -100, "url": "https://weibo.com/login.php"})}, "login_required")
        self.refuses(self.link, {**self.visitor, "statuses/show": page("", status=403)}, "login_required")
        self.refuses(self.link, {**self.visitor, "statuses/show": data(self.row("5000000000000009"))}, "target_mismatch")


class BilibiliTests(ReaderCase):
    link = "https://www.bilibili.com/video/BV1GJ411x7h7"

    def view(self, parts=1, **changes):
        return data({"code": 0, "data": {"bvid": "BV1GJ411x7h7", "aid": 80433022, "cid": 11, "title": "视频", "desc": "-", "pubdate": 1766000000, "duration": 300, "pic": "http://i0.hdslb.com/c.jpg",
                                         "owner": {"name": "某人"}, "stat": {"view": 7}, "pages": [{"cid": 10 + n, "page": n, "part": f"第{n}集", "duration": 100 * n} for n in range(1, parts + 1)], **changes}})

    def test_one_complete_file_per_part(self):
        play = data({"code": 0, "data": {"durl": [{"url": "https://upos-sz-estgcos.bilivideo.com/v.mp4?sign=S"}]}})
        post = self.read(self.link, {"view?bvid=BV1GJ411x7h7": self.view(), "playurl": play})
        self.assertEqual((post.title, post.videos, post.notes, post.duration, post.aliases), ("视频", ["https://upos-sz-estgcos.bilivideo.com/v.mp4?sign=S"], [], 100, ["av80433022"]))
        post = self.read(self.link + "?p=2", {"view?bvid=": self.view(3), "cid=12&": play})
        self.assertEqual((post.id, post.title, post.notes, post.duration), ("BV1GJ411x7h7-p2", "视频 P2 第2集", ["part:2/3"], 200))
        self.assertEqual(self.read("https://www.bilibili.com/video/av80433022", {"view?aid=80433022": self.view(), "playurl": play}).id, "BV1GJ411x7h7")
        self.assertEqual(post.cover, "http://i0.hdslb.com/c.jpg")
        old = self.view(pic="https://i0.hdslb.com/bfs/archive/transparent.png")  # what the first videos have for a cover
        self.assertIsNone(self.read(self.link, {"view?bvid=": old, "playurl": play}).cover)

    def test_a_paid_video_keeps_what_is_public(self):
        post = self.read(self.link, {"view?": self.view(), "playurl": data({"code": -10403, "message": "大会员专享限制"})})
        self.assertEqual((post.videos, post.notes, post.title), ([], ["video:members_only"], "视频"))
        post = self.read(self.link, {"view?": self.view(is_upower_exclusive=True)})  # visitors would get a preview only
        self.assertEqual((post.videos, post.notes), ([], ["video:members_only"]))

    def test_refusals(self):
        self.refuses(self.link, {"view?": data({"code": -404})}, "not_found")
        self.refuses(self.link, {"view?": data({"code": -412})}, "rate_limited")
        # A video that does not come this time is not the same as one for members.
        self.refuses(self.link, {"view?": self.view(), "playurl": page("", status=403)}, "login_required")
        self.refuses(self.link, {"view?": self.view(), "playurl": data({"code": 0, "data": {"durl": []}})}, "unexpected_response")
        self.refuses("https://www.bilibili.com/video/av5", {"view?aid=5": self.view()}, "target_mismatch")
        self.refuses(self.link, {"view?": page("", status=412)}, "rate_limited")
        self.refuses(self.link + "?p=9", {"view?": self.view(2)}, "not_found")
        self.refuses(self.link, {"view?": self.view(bvid="BV1xx411c7mD")}, "target_mismatch")


class TiktokTests(ReaderCase):
    link = "https://www.tiktok.com/@crumbl/video/7711421287968673037"

    def state(self, detail):
        return page('<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">' + json.dumps({"__DEFAULT_SCOPE__": {"webapp.video-detail": detail}}) + "</script>",
                    Set_Cookie="tt_chain_token=anon; domain=.tiktok.com; path=/")

    def item(self, **changes):
        return self.state({"itemInfo": {"itemStruct": {"id": "7711421287968673037", "desc": "words", "createTime": "1766000000", "author": {"uniqueId": "crumbl", "nickname": "Crumbl"},
                                                       "statsV2": {"playCount": "9"}, "video": {"duration": 36, "playAddr": "https://v16-webapp-prime.us.tiktok.com/v.mp4", "cover": "https://p16.tiktokcdn-us.com/c",
                                                       "subtitleInfos": [{"Source": "MT", "Url": "https://v16-webapp.tiktok.com/mt"}, {"Source": "ASR", "Url": "https://v16-webapp.tiktok.com/asr"}]}, **changes}}})

    def test_a_video_with_its_spoken_captions(self):
        post = self.read(self.link, {"/video/7711421287968673037": self.item(), "/asr": page(VTT)})
        self.assertEqual((post.kind, post.captions, post.handle, post.metrics), ("video", "第一句\n第二句 & 完", "crumbl", {"views": 9}))

    def test_captions_lost_to_the_network_are_worth_another_run(self):
        self.refuses(self.link, {"/video/": self.item(), "/asr": ConnectionResetError(), "/mt": ConnectionResetError()}, "network_error")
        self.assertIsNone(self.read(self.link, {"/video/": self.item(), "/asr": page("", status=404), "/mt": page("", status=404)}).captions)

    def test_a_photo_post(self):
        images = {"title": "", "images": [{"imageURL": {"urlList": [f"https://p16.tiktokcdn-us.com/{n}"]}} for n in (1, 2)]}
        post = self.read(self.link.replace("video", "photo"), {"/video/": self.item(imagePost=images)})
        self.assertEqual((post.kind, post.images, post.videos, post.url), ("images", ["https://p16.tiktokcdn-us.com/1", "https://p16.tiktokcdn-us.com/2"], [], self.link.replace("video", "photo")))

    def test_refusals(self):
        self.refuses(self.link, {"/video/": self.state({"statusCode": 10204})}, "not_found")
        self.refuses(self.link, {"/video/": page("<html>please wait</html>")}, "unexpected_response")
        self.refuses(self.link, {"/video/": self.item(id="7711421287968673038")}, "target_mismatch")


class MetaTests(ReaderCase):
    def block(self, *rows):
        return page("".join(f'<script type="application/json" data-sjs>{json.dumps({"deep": [{"node": row}]})}</script>' for row in rows) + '<script type="application/json">{broken</script>')

    def test_a_carousel_keeps_every_picture_and_video(self):
        pieces = [{"image_versions2": {"candidates": [{"url": "https://scontent.cdninstagram.com/1.jpg"}, {"url": "https://small"}]}},
                  {"video_versions": [{"url": "https://scontent.cdninstagram.com/2.mp4"}], "image_versions2": {"candidates": [{"url": "https://scontent.cdninstagram.com/2.jpg"}]}},
                  {"image_versions2": {"candidates": [{"url": "https://scontent.cdninstagram.com/3.jpg"}]}}]
        thin = {"code": "BQ0eAlwhDrw", "user": {"username": "someone"}}
        full = {**thin, "caption": {"text": "words"}, "carousel_media": pieces, "taken_at": 1766000000, "like_count": 4, "user": {"username": "someone", "full_name": "Some One"}}
        other = {**full, "code": "OTHER", "caption": {"text": "another post"}}
        post = self.read("https://www.instagram.com/p/BQ0eAlwhDrw/", {"instagram.com": self.block(thin, other, full)})
        self.assertEqual((post.body, post.author, post.metrics), ("words", "Some One", {"likes": 4}))
        self.assertEqual(([url[-5:] for url in post.images], [url[-5:] for url in post.videos], post.cover[-5:]), (["1.jpg", "3.jpg"], ["2.mp4"], "2.jpg"))

    def test_only_the_requested_post_counts(self):
        other = {"code": "OTHER1", "caption": {"text": "another post"}}
        self.refuses("https://www.instagram.com/p/BQ0eAlwhDrw/", {"instagram.com": self.block(other)}, "not_available")
        self.refuses("https://www.instagram.com/p/BQ0eAlwhDrw/", {"instagram.com": self.block({"code": "BQ0eAlwhDrw", "caption": {"text": "只有文字"}})}, "unexpected_response")
        bare = {"code": "BQ0eAlwhDrw", "user": {"username": "someone"}, "like_count": 1}
        self.refuses("https://www.instagram.com/p/BQ0eAlwhDrw/", {"instagram.com": self.block(bare)}, "not_available")
        self.refuses("https://www.instagram.com/p/BQ0eAlwhDrw/", {"/p/": moved("https://www.instagram.com/accounts/login/?next=x"), "/accounts/": page("")}, "login_required")

    def test_threads_text_without_media(self):
        row = {"code": "DhBo9uzkuuy", "caption": {"text": "一句话"}, "user": {"username": "zuck"}, "text_post_app_info": {}, "image_versions2": {"candidates": []}}
        post = self.read("https://www.threads.net/t/DhBo9uzkuuy", {"threads.": self.block(row)})
        self.assertEqual((post.kind, post.body, post.url), ("post", "一句话", "https://www.threads.com/@zuck/post/DhBo9uzkuuy"))


    def test_a_thread_of_several_posts_stays_together(self):
        def piece(code, words, **changes):
            return {"code": code, "caption": {"text": words}, "user": {"username": "zuck"}, **changes}

        def edges(*nodes, more=False):
            return {"posts": {"edges": [{"node": node} for node in nodes], "page_info": {"has_next_page": more}}}
        photo = {"image_versions2": {"candidates": [{"url": "https://scontent.cdninstagram.com/1.jpg"}]}}
        stranger = {**piece("STRANGER1", "别人的话"), "user": {"username": "other"}}
        row = piece("DhBo9uzkuuy", "第二段", id="42_1", text_post_app_info={"is_reply": True})
        neighbours = {"id": "42_1", "text_post_app_info": {  # a separate piece of the page
            "containing_thread": edges(piece("DhBo9uzkuux", "第一段")), "self_thread": edges(piece("DhBo9uzkuuz", "第三段", **photo), None, stranger, more=True),
            "direct_replies": edges(piece("REPLY123", "回复别人"))}}
        foreign = {"id": "43_1", "text_post_app_info": {"self_thread": edges(piece("OTHER123", "另一串"))}}
        post = self.read("https://www.threads.com/@zuck/post/DhBo9uzkuuy/a-title-in-the-link?hl=en", {"threads.": self.block(row, foreign, neighbours)})
        self.assertEqual((post.kind, post.posts, post.images), ("thread", ["DhBo9uzkuux", "DhBo9uzkuuy", "DhBo9uzkuuz"], ["https://scontent.cdninstagram.com/1.jpg"]))
        self.assertEqual(post.notes, ["thread:longer"])
        self.assertEqual([part.split("\n\n")[1] for part in post.body.split("\n\n---\n\n")], ["第一段", "第二段", "第三段"])
        self.assertTrue(post.body.endswith("第三段\n\n![](https://scontent.cdninstagram.com/1.jpg)"))
        self.assertNotIn("别人", post.body)


class ParserTests(unittest.TestCase):
    def test_titles_skip_counters_links_and_trailing_topics(self):
        cases = {"1/8\nWe release a preview": "We release a preview", "【#大新闻#】公司发布": "【#大新闻#】公司发布", "一句完整的话#热门 #vlog": "一句完整的话", "#日常 #碎碎念": "#日常 #碎碎念",
                 "https://a.b/c\n第二行": "第二行", "![](https://a.b/c.jpg)\n\n图下面的字": "图下面的字", "": None, None: None, "字" * 80: "字" * 59 + "…"}
        for text, title in cases.items():
            with self.subTest(text=text):
                self.assertEqual(headline(text), title)

    def test_half_an_emoji_is_dropped(self):
        self.assertEqual(clean("好\ud83d"), "好")
        self.assertEqual(clean("\ud83d\ude00好"), "😀好")

    def test_numbers_and_times(self):
        self.assertEqual([count(v) for v in (0, "1,234", "1.2万", "10万+", "", None, True, float("nan"), -1, "很多")], [0, 1234, "1.2万", "10万+", None, None, None, None, None, None])
        self.assertEqual([stamp(v) for v in (1766000000, "1766000000", 1766000000123, "Tue Dec 23 14:10:10 +0800 2026", 0, "yesterday", None, 10 ** 30)],
                         ["2025-12-17T19:33:20Z"] * 3 + ["2026-12-23T06:10:10Z"] + [None] * 4)

    def test_embedded_json_among_broken_scripts(self):
        self.assertEqual(embedded('<script type="application/json" data-sjs>{"a":1}</script><script>{"b":2}</script><script type="application/json">{bad</script>'
                                  + '<script type="application/json">' * 50000), [{"a": 1}])

    def test_script_state_with_values_json_does_not_know(self):
        text = '<script>window.S = {"a":undefined,"b":"undefined, \\"x\\"","c":new Set([1,2]),"d":new Map()};var z={}</script>'
        self.assertEqual(assigned(text, "window.S"), {"a": None, "b": 'undefined, "x"', "c": [1, 2], "d": []})
        self.assertIsNone(assigned("window.S = {broken", "window.S"))
        self.assertIsNone(assigned("nothing", "window.S"))

    def test_foreign_text_is_defused(self):
        self.assertEqual((clean("<img src=x>\u202e a\x00\r\n\n\n\nb  c"), prose("<img src=x> a")), ("<img src=x> a\n\nb c", "&lt;img src=x> a"))
        self.assertEqual((clean("  "), clean(5), spoken("no captions")), (None, None, None))


if __name__ == "__main__":
    unittest.main()
